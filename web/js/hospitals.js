import { apiGet } from "./api.js";

function escapeHtml(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

export async function bindHospitalSuggest(inputId) {
  const input = document.getElementById(inputId);
  if (!input) return;
  let list = document.getElementById("hospital-suggest");
  if (!list) {
    list = document.createElement("datalist");
    list.id = "hospital-suggest";
    document.body.appendChild(list);
  }
  input.setAttribute("list", "hospital-suggest");
  input.setAttribute("placeholder", input.getAttribute("placeholder") || "例如：北京协和医院");
  try {
    const data = await apiGet("/api/auth/hospitals");
    const names = Array.isArray(data?.hospitals) ? data.hospitals : [];
    list.innerHTML = names.map((name) => `<option value="${escapeHtml(name)}"></option>`).join("");
  } catch {
    // 建议列表失败时仍允许手填医院全称。
  }
}
