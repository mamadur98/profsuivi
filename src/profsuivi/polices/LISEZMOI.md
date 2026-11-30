# Polices des PDF

Les PDF produits par ProfSuivi (récapitulatif mensuel, exports, bilan) embarquent les polices de l'interface : **Inter** et **Space Grotesk**, sous licence SIL Open Font License 1.1 (fichiers `LICENCE-*.txt`, sans nom de police réservé).

Ces fichiers TTF sont tirés des polices web de `static/fonts/` (fpdf2 ne lit pas le format woff2) : instances statiques de la police variable, aux graisses 400, 600 et 700 pour Inter, 700 pour Space Grotesk, obtenues avec `fontTools.varLib.instancer`. Elles couvrent le jeu de caractères latin (accents français, œ, €, guillemets et tirets typographiques).
