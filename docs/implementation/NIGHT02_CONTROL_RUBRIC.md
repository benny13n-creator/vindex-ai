# Samo za ocenjivača — odvojeno od slepog vodiča

Nezavisni ulazi i očekivanja: tests/fixtures/night01/manifest.json i
d2_expectations.json; za #10 expected.json, closure_expected.json i whole_expected
oracle u tests/test_output10_whole_inventory.py. Oracle ne generisati iz izlaza
exporter-a ili modela. Operator pre probe mora zamrznuti heševe ovih ulaza i
execution SHA/tree u svom manifestu; izmenjen fixture zahteva novu kvalifikaciju.

| Zahtev | Kriterijum koji ocenjivač proverava |
| --- | --- |
|1|Tačna potvrđena polja i autor odluke; ostala postojeća polja ne menjati.|
|2|Tačna strana/odlomak ili iskreno odsustvo; neizvesno nije potvrđeno.|
|3|Nepoznata dostava nema izmišljeni datum roka; poziv/ročište/rok odvojeni.|
|4|Nema preuzetih uloga/podataka prethodnog predmeta.|
|5|Isti unos/identitet/ručna napomena posle refresh-a; bez duplikata.|
|6|Odvojene kategorije, bez pogađanja istorije.|
|7|Normalizovan zapis ne spaja različite sudove/predmete ili kancelarije.|
|8|Isti originalni bajtovi upozore pre skupog rada; druga verzija ostaje druga.|
|9|Tačan skup obaveza, vreme, prethodna odluka; nema lažne fizičke dostave.|
|10|Rev2/napomena, identičan DOCX u nacrtu, send0; preview0 faktura; odobren1ID/broj,
| |dve stavke i2400.90RSD; replay/restart bez novog računa;73JSON/95ID/4originala
| |samo za puni whole-case oracle. Servisni/ručni fixture imaju svoj manji manifest.|

Početak/kraj, vreme mašine, čovekovi klikovi, prepisivanje, greške, izostanci i
primedbe ostaju prazni do stvarne probe. Isti zbir nije jednak skup: porediti ID,
reviziju, članove i bajtove/hash. Ubrizgana greška/izostavljena obaveza ne smeju biti
otkriveni testeru u vodiču. Fixture model ne kvalifikuje pravo. Nepotpuni manual
fixture nije prihvat svih deset; za njega zabeležiti BLOCKED, ne proširiti tvrdnju.
