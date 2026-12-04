// 教学评估站顶栏：按角色显示导航项，展示当前用户与退出。
import { apiPost, fetchMe } from "./api.js";

async function initNav() {
  const me = await fetchMe().catch(() => null);
  const slot = document.getElementById("teach-user");
  if (!me || !slot) return;
  document.querySelectorAll(".teach-nav [data-role]").forEach((link) => {
    if (link.dataset.role.split(" ").includes(me.role)) link.classList.remove("hidden");
  });
  const name = document.createElement("span");
  name.className = "teach-user-name";
  name.textContent = me.display_name || me.username;
  const logout = document.createElement("button");
  logout.type = "button";
  logout.className = "btn";
  logout.textContent = "退出";
  logout.addEventListener("click", async () => {
    await apiPost("/api/auth/logout").catch(() => null);
    window.location.href = "/login";
  });
  slot.replaceChildren(name, logout);
}

initNav();
