# Bojan #10 — samostalna lokalna sintetička proba

Ovo je proba postojećeg V2 interfejsa sa izričitim Auth/HTTP/DB/Storage i
draft-transport dvojnicima. Nije prijava na stvarni nalog, Gmail ili produkciju.
Ne unosite stvarne adrese, dokumente ili podatke klijenata. Stručni prihvat nije
unapred zabeležen. Ne pokrećite slanje, plaćanje ili povezivanje naloga.

Preduslovi: postojeći Python sa projektnim zavisnostima i Node. Bez instalacije
ili preuzimanja. Iz korena `output10-repository` pokrenite:

```text
python -m scripts.output10_lab.manual --artifacts ../output10-evidence/final-release-20261222/final/4509e24f3b80495db25321343cbebc21 --invoice-manifest ../output10-evidence/final-release-20261222/final-invoice/0616318943e4421fabfede568f8142d7/manifest.json
```

Otvorite tačnu `http://127.0.0.1:<port>/api/output10-test/enter` adresu koju komanda
ispiše. Port se dodeljuje ovom sopstvenom serveru; ranije sesije ostaju netaknute.
Izaberite „Uđi u sintetički predmet A“. To je vidljivo označena testna sesija,
bez GoTrue prijave ili privilegija na stvarnom Vindexu. Ne otvarajte produkciju.

1. Zabeležite početno vreme. U predmetu A otvorite sačuvani „Dopis A“, odaberite
   reviziju 2 i preuzmite Word na memorandumu. Pregledajte stvarni preuzeti fajl
   u svom postojećem čitaču. Zapišite šta smatrate nejasnim ili pogrešnim.
2. U istom prikazu unesite sintetičkog primaoca `synthetic-a@example.invalid`,
   naslov „Sintetički pregled — predmet A“ i ovaj sintetički ulazni tekst:

   ```text
   Poštovani,
   U prilogu je sačuvana revizija 2. Ništa nije poslato.
   ```

   Proverite prilog i izričito potvrdite primaoca. Pripremite neposlatu EML poruku.
   Zatim pregledajte sačuvane podatke i, ako želite, potvrdite označeni **testni**
   nacrt. Zapišite koje poruke o ishodu interfejs prikazuje; ne koristite Gmail.
3. Otvorite Naplatu istog predmeta. Izaberite dve pripremljene sintetičke stavke,
   klijenta A, PDV 20, datum 10.03.2030. i dospeće 09.04.2030. Kao osnov unesite
   `SYNTHETIC FIXTURE ONLY, NOT TAX ADVICE`. Pregledajte obračun. Tek nakon ličnog
   pregleda odobrite prikazani obračun u ovom dvojniku. Preuzmite PDF i izveštaj.
   Osvežite predmet i proverite šta je ostalo sačuvano.
4. U Pregledu istog predmeta pročitajte obuhvat izvoza, preuzmite ZIP i pregledajte
   manifest i originale. Nemojte zaključivati da arhiva pokriva sve module samo
   zato što je preuzimanje uspelo. Prebacite se na predmet B i proverite njegove
   podatke bez kopiranja ID-jeva ili ponovnog unosa podataka iz A.
5. Zabeležite završno vreme, stvarne klikove, ručne unose, greške, nejasne poruke
   i sve što niste mogli proveriti. Sačuvajte svoje primedbe lokalno. Ništa se
   automatski ne šalje Bojanu, osnivaču ili klijentu.

Ako odstupi očekivani tok, sačuvajte snimak sintetičkog ekrana i stanite.
Zaustavljanje: `Ctrl+C` u terminalu komande. Ponovno pokretanje pravi svež
**memorijski fixture**; nije restart prave aplikacije nad trajnom bazom i ne
kvalifikuje servisni oporavak. Za taj dokaz postoje zasebne laboratorijske kapije.

Kontrolna rubrika je odvojena od ovog vodiča. Ocenjivač je ne daje testeru pre
probe. Vreme čoveka i stručni sud upisuje samo stvarni tester.
