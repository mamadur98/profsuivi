// ProfSuivi : petits comportements de l'interface.

// Demande une confirmation avant d'envoyer un formulaire marqué data-confirmer="…".
document.addEventListener("submit", function (evenement) {
  const formulaire = evenement.target;
  const message = formulaire.getAttribute && formulaire.getAttribute("data-confirmer");
  if (message && !window.confirm(message)) {
    evenement.preventDefault();
    evenement.stopImmediatePropagation();
  }
}, true);

// Une case marquée data-desactive="#champ" désactive ce champ quand elle est cochée
// (par exemple « Fin pas encore connue »). Écouté en phase de capture, pour que le
// champ soit réactivé avant l'enregistrement automatique.
document.addEventListener("change", function (evenement) {
  const selecteur = evenement.target.getAttribute && evenement.target.getAttribute("data-desactive");
  if (!selecteur) return;
  const champ = document.querySelector(selecteur);
  if (champ) champ.disabled = evenement.target.checked;
}, true);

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
