"""FastAPI 入口。"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import Scope

from app.auth import get_optional_user
from app.config import PROJECT_ROOT, settings
from app.models import ROLE_DOCTOR, User
from app.routers.admin import admin_router
from app.routers.attempts import attempts_router
from app.routers.auth import auth_router, me_router
from app.routers.tasks import questions_router, storage_router, tasks_router
from app.routers.teach import teach_router

WEB_ROOT: Path = PROJECT_ROOT / "web"
HTML_CACHE_CONTROL: Final = (
    "public, max-age=0, s-maxage=3600, "
    "stale-while-revalidate=86400, stale-if-error=86400"
)
# ponytail: 静态文件未内容哈希；浏览器 TTL 限 1h，Railway 每次部署全量清缓存。
STATIC_CACHE_CONTROL: Final = (
    "public, max-age=3600, s-maxage=86400, "
    "stale-while-revalidate=604800, stale-if-error=604800"
)


class CacheControlledStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = STATIC_CACHE_CONTROL
        return response


def create_app() -> FastAPI:
    if settings.has_insecure_secret_key:
        raise RuntimeError(
            "生产环境检测到默认 SECRET_KEY；会话 Cookie 可被伪造。"
            "请在部署平台设置 32+ 字节随机 SECRET_KEY 后重启。"
        )

    app = FastAPI(
        title="ThyroPADA",
        description="甲状腺超声图像判读与数据标注平台 API",
        version="0.1.0",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie="thyquiz_session",
        max_age=settings.session_hours * 3600,
        https_only=settings.is_production,
        same_site="lax",
    )

    @app.get("/api/health", tags=["health"])
    async def health() -> JSONResponse:
        return JSONResponse(
            {
                "status": "ok",
                "version": "0.1.0",
                "env": settings.app_env,
                "site_profile": settings.site_profile,
            }
        )

    @app.get("/favicon.ico", include_in_schema=False)
    async def favicon() -> Response:
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
            '<path fill="#1a1916" d="M5 6c5 0 9 4 9 10s-3 10-7 10c-3 0-4-4-4-9S3 6 5 6Z"/>'
            '<path fill="#1a1916" d="M27 6c-5 0-9 4-9 10s3 10 7 10c3 0 4-4 4-9S29 6 27 6Z"/>'
            '<path fill="#2545c7" d="M13 14h6v5h-6z"/></svg>'
        )
        return Response(content=svg, media_type="image/svg+xml")

    # 业务路由
    app.include_router(auth_router)
    app.include_router(me_router)
    app.include_router(tasks_router)
    app.include_router(questions_router)
    app.include_router(attempts_router)
    app.include_router(admin_router)
    app.include_router(teach_router)  # AI 教学评估站；非 teaching 部署下整体 404
    app.include_router(storage_router)  # 鉴权图片下发

    # 静态前端资源 —— web/ 下 css / js / html
    if WEB_ROOT.exists():
        app.mount("/static", CacheControlledStaticFiles(directory=WEB_ROOT), name="static")

    # 页面
    def _page(name: str):
        async def _serve() -> FileResponse:
            return FileResponse(
                WEB_ROOT / name,
                headers={"Cache-Control": HTML_CACHE_CONTROL},
            )

        return _serve

    # 同一套代码两种部署：教学评估站的首页与作答页换成带 AI 面板的版本。
    async def _home() -> FileResponse:
        name = "teach_home.html" if settings.is_teaching_site else "index.html"
        return FileResponse(WEB_ROOT / name, headers={"Cache-Control": HTML_CACHE_CONTROL})

    async def _register() -> FileResponse:
        name = "teach_register.html" if settings.is_teaching_site else "register.html"
        return FileResponse(WEB_ROOT / name, headers={"Cache-Control": HTML_CACHE_CONTROL})

    @app.get("/teach/guide", include_in_schema=False)
    def reading_guide(user: User | None = Depends(get_optional_user)) -> Response:
        if not settings.is_teaching_site:
            raise HTTPException(404)
        headers = {"Cache-Control": "private, no-store"}
        if user is None:
            return RedirectResponse("/login", headers=headers)
        if user.role == ROLE_DOCTOR and not user.baseline_completed:
            return RedirectResponse("/teach/baseline", headers=headers)
        return FileResponse(WEB_ROOT / "teach_guide.html", headers=headers)

    app.add_api_route("/", _home, include_in_schema=False, methods=["GET"])
    app.add_api_route(
        "/teach/baseline",
        _page("teach_baseline.html"),
        include_in_schema=False,
        methods=["GET"],
    )
    app.add_api_route(
        "/teach/post-training",
        _page("teach_post_training.html"),
        include_in_schema=False,
        methods=["GET"],
    )
    app.add_api_route(
        "/teach/quiz/{attempt_id}",
        _page("teach_quiz.html"),
        include_in_schema=False,
        methods=["GET"],
    )
    app.add_api_route("/login", _page("login.html"), include_in_schema=False, methods=["GET"])
    app.add_api_route("/register", _register, include_in_schema=False, methods=["GET"])
    app.add_api_route(
        "/forgot", _page("forgot.html"), include_in_schema=False, methods=["GET"]
    )
    app.add_api_route("/author", _page("author.html"), include_in_schema=False, methods=["GET"])
    app.add_api_route(
        "/author/tasks/{code}",
        _page("author_task.html"),
        include_in_schema=False,
        methods=["GET"],
    )
    app.add_api_route("/admin", _page("admin.html"), include_in_schema=False, methods=["GET"])

    # 答题页 + 结果页
    app.add_api_route(
        "/quiz/{attempt_id}", _page("quiz.html"), include_in_schema=False, methods=["GET"]
    )
    app.add_api_route(
        "/result/{attempt_id}", _page("result.html"), include_in_schema=False, methods=["GET"]
    )

    return app


app = create_app()
