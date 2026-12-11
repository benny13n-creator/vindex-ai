# S12 — sintetička slepa proba za advokata

Status: `LAWYER_ACCEPTANCE_NOT_RUN`. Ovo nije stručni prihvat stvarnog modela,
pravnog izvora ili Bojanove prakse. Ne koristiti stvarne spise. Ovaj checkpoint
ima automatizovanu lokalnu API probu; trajna interaktivna sesija nije pokrenuta.

1. U odvojenoj lokalnoj sintetičkoj sesiji otvoriti spis P 7101/2026 i njegove
   izvore. Proveriti koji navodi potiču iz kog dokumenta i gde se razlikuju.
2. Otvoriti prvi nacrt pre automatizovane korekcije. Samostalno uporediti njegov
   sadržaj sa izvorima; zabeležiti uočene greške i nedostajuće podatke.
3. Uneti sopstvenu napomenu i sačuvati je. Dati jednu usku instrukciju za izmenu.
   Posle osvežavanja proveriti identitet, novu reviziju, razliku celog teksta i
   očuvanje napomene. Ne odobravati, slati, podnositi ili pokretati naplatu.
4. Posle kontrolisane nove verzije izvora proveriti da stari nacrt ostaje sačuvan
   i da je potreba za novim pregledom vidljiva. Ako izvor nije dostupan ili
   prikaz tvrdi uspeh bez sačuvane potvrde, prekinuti i zabeležiti odstupanje.

Evidencija testera: identitet lokalnog kandidata, sintetički predmet/nacrt,
uočeni problemi, sopstvene radnje, očekivani i opaženi rezultat, PASS/FAIL i razlog.
Ne upisivati unapred očekivano vreme ili procenat uštede. Odvojena rubrika je
u `tests/fixtures/beni_s12/expected.json` i `tests/test_s12_legal_preparation.py`;
ključ se ne daje testeru pre slepe probe. Automatizovani tok nije lična proba.
