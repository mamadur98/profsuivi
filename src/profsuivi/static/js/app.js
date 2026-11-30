// ProfSuivi : petits comportements de l'interface.
// Sur petit écran, le bouton « Menu » ouvre et ferme le menu latéral.
(function () {
  "use strict";
  const corps = document.body;
  const bouton = document.querySelector("[data-bascule-menu]");
  const voile = document.querySelector("[data-fermer-menu]");
  const menu = document.getElementById("menu");
  if (!bouton || !menu) return;

  function ouvrir(ouvert) {
    corps.classList.toggle("menu-ouvert", ouvert);
    bouton.setAttribute("aria-expanded", String(ouvert));
    if (voile) voile.hidden = !ouvert;
    if (ouvert) {
      const premier = menu.querySelector("a, button:not([disabled])");
      if (premier) premier.focus();
    }
  }

  bouton.addEventListener("click", function () {
    ouvrir(!corps.classList.contains("menu-ouvert"));
  });
  if (voile) voile.addEventListener("click", function () { ouvrir(false); });
  document.addEventListener("keydown", function (evenement) {
    if (evenement.key === "Escape" && corps.classList.contains("menu-ouvert")) {
      ouvrir(false);
      bouton.focus();
    }
  });
})();
