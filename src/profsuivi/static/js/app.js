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

// Un élément marqué data-visible-si="nom=valeur" n'est affiché que si le champ « nom »
// du même formulaire vaut « valeur » (par exemple le nouveau dossier à créer).
function mettreAJourVisibilite(formulaire) {
  formulaire.querySelectorAll("[data-visible-si]").forEach(function (element) {
    const [nom, valeur] = element.getAttribute("data-visible-si").split("=");
    const champ = formulaire.querySelector('[name="' + nom + '"]:checked') || formulaire.querySelector('select[name="' + nom + '"]');
    element.hidden = !champ || champ.value !== valeur;
  });
}
document.addEventListener("change", function (evenement) {
  if (evenement.target.hasAttribute && evenement.target.hasAttribute("data-commande-visibilite") && evenement.target.form) {
    mettreAJourVisibilite(evenement.target.form);
  }
});
document.querySelectorAll("form").forEach(mettreAJourVisibilite);
// Contenu remplacé par HTMX (par exemple une carte du cahier de textes) : même mise à jour.
document.addEventListener("htmx:load", function (evenement) {
  const element = evenement.detail && evenement.detail.elt;
  if (!element || !element.querySelectorAll) return;
  if (element.tagName === "FORM") mettreAJourVisibilite(element);
  element.querySelectorAll("form").forEach(mettreAJourVisibilite);
});

// Une liste marquée data-coche-selon="#case" coche ou décoche cette case selon l'option
// choisie (attribut data-coche="1" ou "0") : « compter dans mes heures » selon le type d'événement.
document.addEventListener("change", function (evenement) {
  const liste = evenement.target;
  const selecteur = liste.getAttribute && liste.getAttribute("data-coche-selon");
  if (!selecteur || !liste.selectedOptions || !liste.selectedOptions[0]) return;
  const caseACocher = document.querySelector(selecteur);
  if (caseACocher) caseACocher.checked = liste.selectedOptions[0].getAttribute("data-coche") === "1";
});

// Un champ caché marqué data-copie-de="#champ" reçoit, à l'envoi, la valeur de ce champ
// (le texte du titulaire, saisi dans un autre formulaire, part avec l'analyse).
document.addEventListener("submit", function (evenement) {
  evenement.target.querySelectorAll && evenement.target.querySelectorAll("[data-copie-de]").forEach(function (champ) {
    const source = document.querySelector(champ.getAttribute("data-copie-de"));
    if (source) champ.value = source.value;
  });
}, true);

// Un formulaire marqué data-attente="…" affiche ce message sur son bouton pendant l'envoi
// (génération par l'IA : cela peut prendre une minute ou deux).
document.addEventListener("submit", function (evenement) {
  const formulaire = evenement.target;
  const message = formulaire.getAttribute && formulaire.getAttribute("data-attente");
  if (!message || evenement.defaultPrevented) return;
  const bouton = evenement.submitter || formulaire.querySelector('button[type="submit"]');
  if (!bouton) return;
  bouton.textContent = message;
  formulaire.setAttribute("aria-busy", "true");
  setTimeout(function () { formulaire.querySelectorAll('button[type="submit"]').forEach(function (b) { b.disabled = true; }); }, 0);
});

// Paramètres de l'IA : les boutons « Claude / Autre service » montrent le formulaire correspondant,
// et le choix d'un service connu remplit son adresse.
function majServiceIA() {
  const choisi = document.querySelector("[data-bascule-service]:checked");
  document.querySelectorAll("form[data-service]").forEach(function (formulaire) {
    formulaire.hidden = !!choisi && formulaire.getAttribute("data-service") !== choisi.value;
  });
}
document.addEventListener("change", function (evenement) {
  const cible = evenement.target;
  if (cible.hasAttribute && cible.hasAttribute("data-bascule-service")) majServiceIA();
  if (cible.hasAttribute && cible.hasAttribute("data-remplit-adresse") && cible.selectedOptions[0]) {
    const adresse = cible.selectedOptions[0].getAttribute("data-adresse");
    const champ = cible.form && cible.form.querySelector('[name="url"]');
    if (adresse && champ) champ.value = adresse;
  }
});
majServiceIA();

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
