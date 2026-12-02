(function () {
  const form = document.getElementById("login-form");
  const errorEl = document.getElementById("login-error");
  if (!form) return;

  const params = new URLSearchParams(location.search);
  let nextPath = params.get("next") || "/live";
  if (!nextPath.startsWith("/") || nextPath.startsWith("//")) {
    nextPath = "/live";
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorEl.hidden = true;

    const username = document.getElementById("login-user")?.value.trim() ?? "";
    const password = document.getElementById("login-pass")?.value ?? "";
    if (!username || !password) {
      errorEl.textContent = "Informe usuário e senha.";
      errorEl.hidden = false;
      return;
    }

    const submit = form.querySelector('button[type="submit"]');
    submit?.setAttribute("disabled", "disabled");

    try {
      const res = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({ username, password }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        const detail = data.detail;
        const message = Array.isArray(detail)
          ? detail[0]?.msg || "Usuário ou senha inválidos."
          : detail || "Usuário ou senha inválidos.";
        errorEl.textContent = message;
        errorEl.hidden = false;
        return;
      }
      location.href = nextPath;
    } catch {
      errorEl.textContent = "Não foi possível conectar ao servidor.";
      errorEl.hidden = false;
    } finally {
      submit?.removeAttribute("disabled");
    }
  });
})();