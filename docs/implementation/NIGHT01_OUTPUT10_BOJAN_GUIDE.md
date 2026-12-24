# Bojan #10 — samostalna lokalna sintetička proba

## Aktuelna NIGHT03 komanda (24.12.2026)

Iz radnog direktorijuma `night-03/a-output10`, sa postojećim projektnim Python/Node okruženjem, proverena je sledeća priprema. Putanje su lokalni sintetički artefakti ovog izvršavanja, ne adrese servisa:

```text
python -X utf8 -B -m scripts.output10_lab.manual --artifacts "../evidence/GATE1-final-313/aa66f152b97444719dc9aa25432dce69" --invoice-manifest "../evidence/C-native-corrected/invoice/9b874053b3094b41b977bb894e8bd162/manifest.json"
```

Operator je proverio isti poziv sa dodatim `--smoke`: sopstveni loopback server startuje, početna finansijska/transportna stanja su prazna i port se zatvara posle probe (`G-manual-start-smoke.json`). Bez `--smoke` ostaje otvoren dok operator ne pritisne Ctrl+C. Koristiti tačnu novu adresu koju ispiše. Nema unapred ostavljenog aktivnog servera, stvarnog GoTrue-a ili Gmail naloga; restart ovog memorijskog fixture-a resetuje ga. Stare instance61739/61740/61741 nisu dirane. Sadržaj i granice sledećeg vodiča ostaju iste; starija komanda ispod je istorijska.

Ova komanda je **rehearsal kontrola interfejsa sa statičkim kvalifikovanim artefaktima**. Ne dokazuje da ZIP ponovo čita upravo kreiranu fakturu iz trajne baze niti da je minimalni fixture isti neprazni73-category inventar iz GATE1. Ne koristiti je kao konačan Bojanov prihvat četiri poslovna izlaza ili kao zamenu za GATE F. Za taj prihvat potreban je pokrenut i kvalifikovan privatni GoTrue/PostgREST/PG/Storage/V2 LAB, jedan stvarni sintetički posao od skena i njegovi uzastopni sačuvani izlazi. Ta sesija trenutno nije dostupna; vodič i kontrolna rubrika su pripremljeni, **SESSION_BLOCKED / LAWYER_ACCEPTANCE_NOT_RUN**.

---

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
