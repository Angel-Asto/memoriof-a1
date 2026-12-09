/* InMemoryOf — interacciones (sin dependencias, compatible con CSP estricta) */
(function () {
  "use strict";
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  /* Navegación */
  const nav = $("[data-nav]");
  const toggle = $("[data-nav-toggle]");
  if (nav && toggle) {
    toggle.addEventListener("click", () => {
      const open = nav.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(open));
    });
    $$("#menu a").forEach((a) => a.addEventListener("click", () => {
      nav.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
    }));
    const onScroll = () => nav.classList.toggle("is-scrolled", window.scrollY > 40);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
  }

  /* Mensajes flash */
  $$("[data-flash]").forEach((el) => {
    const close = () => el.remove();
    $("[data-flash-close]", el)?.addEventListener("click", close);
    setTimeout(close, 7000);
  });

  /* Pestañas accesibles */
  $$("[data-tabs]").forEach((tablist) => {
    const tabs = $$("[role=tab]", tablist);
    const activate = (tab, focus) => {
      tabs.forEach((t) => {
        const selected = t === tab;
        t.setAttribute("aria-selected", String(selected));
        t.tabIndex = selected ? 0 : -1;
        const panel = document.getElementById(t.getAttribute("aria-controls"));
        if (panel) panel.hidden = !selected;
      });
      if (focus) tab.focus();
      history.replaceState(null, "", "#" + tab.dataset.hash);
    };
    tabs.forEach((tab, i) => {
      tab.addEventListener("click", () => activate(tab));
      tab.addEventListener("keydown", (e) => {
        if (e.key === "ArrowRight") activate(tabs[(i + 1) % tabs.length], true);
        if (e.key === "ArrowLeft") activate(tabs[(i - 1 + tabs.length) % tabs.length], true);
      });
    });
    const fromHash = tabs.find((t) => "#" + t.dataset.hash === location.hash);
    if (fromHash) activate(fromHash);
  });

  /* Galería con lightbox (teclado + gestos) */
  const lightbox = $("[data-lightbox]");
  const items = $$("[data-gallery-item]");
  if (lightbox && items.length) {
    const img = $("img", lightbox);
    const cap = $("figcaption", lightbox);
    let index = 0;
    let lastFocus = null;
    const show = (i) => {
      index = (i + items.length) % items.length;
      img.src = items[index].dataset.full;
      img.alt = items[index].dataset.caption || "Foto del homenaje";
      cap.textContent = items[index].dataset.caption || "";
    };
    const open = (i) => {
      lastFocus = document.activeElement;
      show(i);
      lightbox.classList.add("is-open");
      document.body.style.overflow = "hidden";
      $(".lightbox__close", lightbox).focus();
    };
    const close = () => {
      lightbox.classList.remove("is-open");
      document.body.style.overflow = "";
      lastFocus?.focus();
    };
    items.forEach((el, i) => el.addEventListener("click", () => open(i)));
    $(".lightbox__close", lightbox).addEventListener("click", close);
    $(".lightbox__prev", lightbox).addEventListener("click", () => show(index - 1));
    $(".lightbox__next", lightbox).addEventListener("click", () => show(index + 1));
    lightbox.addEventListener("click", (e) => { if (e.target === lightbox) close(); });
    document.addEventListener("keydown", (e) => {
      if (!lightbox.classList.contains("is-open")) return;
      if (e.key === "Escape") close();
      if (e.key === "ArrowLeft") show(index - 1);
      if (e.key === "ArrowRight") show(index + 1);
    });
    let startX = null;
    lightbox.addEventListener("touchstart", (e) => { startX = e.touches[0].clientX; }, { passive: true });
    lightbox.addEventListener("touchend", (e) => {
      if (startX === null) return;
      const dx = e.changedTouches[0].clientX - startX;
      if (Math.abs(dx) > 50) show(index + (dx < 0 ? 1 : -1));
      startX = null;
    });
  }

  /* Velas y flores (AJAX con token CSRF; funciona también sin JS) */
  $$("[data-tribute]").forEach((form) => {
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("button", form);
      btn.disabled = true;
      try {
        const res = await fetch(form.action, {
          method: "POST",
          body: new FormData(form),
          headers: { Accept: "application/json" },
          credentials: "same-origin",
        });
        if (!res.ok) throw new Error(res.status);
        const data = await res.json();
        $("[data-count]", form).textContent = data.count.toLocaleString("es-CL");
        btn.classList.add("is-done");
        $("small", form).textContent = data.added
          ? (form.dataset.tribute === "vela" ? "¡Gracias por encender una vela!" : "¡Gracias por tu flor!")
          : "Ya dejaste tu tributo hoy";
      } catch (err) {
        form.submit();
      } finally {
        btn.disabled = false;
      }
    });
  });

  /* Copiar enlace / compartir */
  $$("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const text = btn.dataset.copy;
      try {
        await navigator.clipboard.writeText(text);
      } catch (e) {
        const ta = document.createElement("textarea");
        ta.value = text; document.body.appendChild(ta); ta.select();
        document.execCommand("copy"); ta.remove();
      }
      const original = btn.innerHTML;
      btn.textContent = "¡Enlace copiado!";
      setTimeout(() => { btn.innerHTML = original; }, 1800);
    });
  });
  $$("[data-share]").forEach((btn) => {
    if (!navigator.share) { btn.hidden = true; return; }
    btn.addEventListener("click", () => {
      navigator.share({ title: btn.dataset.title, url: btn.dataset.share }).catch(() => {});
    });
  });

  /* Confirmaciones para acciones destructivas */
  $$("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (e) => {
      if (!window.confirm(form.dataset.confirm)) e.preventDefault();
    });
  });
  $$("button[data-confirm]").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      if (!window.confirm(btn.dataset.confirm)) e.preventDefault();
    });
  });

  /* Mostrar/ocultar código de acceso según visibilidad */
  const vis = $("#visibility");
  const codeField = $("[data-access-code]");
  if (vis && codeField) {
    const sync = () => { codeField.hidden = vis.value !== "privado"; };
    vis.addEventListener("change", sync);
    sync();
  }

  /* Contador de caracteres */
  $$("textarea[maxlength]").forEach((ta) => {
    const counter = document.createElement("div");
    counter.className = "hint";
    ta.after(counter);
    const update = () => { counter.textContent = `${ta.value.length} / ${ta.maxLength}`; };
    ta.addEventListener("input", update);
    update();
  });

  /* Aparición suave al hacer scroll */
  const reveals = $$(".reveal");
  if ("IntersectionObserver" in window && reveals.length) {
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) { entry.target.classList.add("is-visible"); io.unobserve(entry.target); }
      });
    }, { threshold: 0.12 });
    reveals.forEach((el) => io.observe(el));
  } else {
    reveals.forEach((el) => el.classList.add("is-visible"));
  }
})();
