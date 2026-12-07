# Javni sajt: od primera predmeta do detalja proizvoda

## Arhitektura

- Početna za novog advokata: razlikovanje navoda uz dva izvora → četiri koraka rada → tri oblasti proizvoda → stručna kontrola i poverljivost → primer.
- Primer je prva stavka navigacije i glavni poziv na početnoj. Direktno sidro otvara poređenje dva izmišljena izvoda bez naloga. Ispod ostaje kontinuirani opis celog predmeta.
- „Kako radi“ je vodič, „Funkcionalnosti“ katalog prema postojećem registru, „Bezbednost“ detaljan opis, a „Prijava“ ulaz u aplikaciju. Zadržani su javni URL-ovi, preusmerenja, forma i njeno ponašanje, pravni dokumenti i odluka da se rani pristup ne promoviše na početnoj.
- Urednički ritam: početni kadar, ručni izbor četiri poglavlja, smena grafita i papirnog panela iz palete aplikacije, normalan skrol. Kratka animacija samo pri promeni kadra, bez automatske rotacije i bez animacije pri smanjenom pokretu. Bez JavaScripta čitljiva su sva poglavlja. Nema novih biblioteka, trackera ni sadržaja druge platforme.

## Odnos sa kanonskim pravcem

PAD-001 i osnivački pravac određuju predmet kao osnovu sistema. Plan Benija ima veći cilj: odobreni ulaz pokreće rad bez ručnog zadavanja; novi dokaz može tražiti preispitivanje prethodnog rada; advokat zadržava stručnu odluku i spoljno slanje. Javni prikaz koristi postojeće, proverljive radnje i ne izjednačava instaliran kod, sintetički test i aktivnu funkciju. Ni autonomni mejl → nacrt, ni proaktivno praćenje propisa, ni kapacitet 500 nisu javne tvrdnje ovog paketa.

- Prijem i izvori: B01–B04, C01–C04/C08; označeni izmišljeni izvodi nisu snimak niti dokaz automatskog rada u pravom predmetu.
- Obaveze: D01–D05; potvrda je odluka advokata, ne garancija tačnosti roka.
- Nacrt i naplata: F01–F03, I01–I03; opis korisnika je ulaz za dostupni tok, izvoz u Word nije slanje.
- Naknadna zamena javnog primera autonomnim tokom: tek posle aktivacije i dokaza od stvarnog odobrenog ulaza, kroz istoimenovani predmet i pregled/izmenu advokata; ustanoviti stvarne granice obrade podataka. Ne objavljivati razvojni plan.

## Granica izdanja

Promena je javni marketing/frontend. Nema izmena API ugovora, prijave, pravnih stranica, backend obrade ili postavki. Privatnost i rad Benija nisu predmet marketinške verifikacije.

## Revizija: svetlo izdanje i javno objašnjenje Benija

Osnivač je izričito tražio da javni sajt detaljno predstavi ciljni način rada Benija pre pune dostupnosti. Javno se objašnjavaju korisnički tok i granice, ne interni razvojni plan, sprintovi, rok isporuke ili rezultati neizvršenih proba. Početna i stranica /beni jasno razlikuju planirani tok od trenutno dostupnog primera, uključujući odsustvo samostalnog slanja i potvrde roka. Promena odobrenog sadržaja ne znači odobrenje za uvođenje klijentskih podataka, uključivanje Benija ili produkcioni deploy.

Paleta javnog sajta koristi svetlu varijantu istih tokena kao aplikacija, sa čeličnoplavim panelima. Portret je statički prikaz postojeće komponente VxBeniIdentity (podrazumevani upright-v2), izvezen lokalno u 480 × 600 i optimizovan u WebP. Aplikaciona komponenta nije kopirana u javni JavaScript i ostaje neizmenjena. Raspored je urednički; kratki ulazni pokret poštuje prefers-reduced-motion.
