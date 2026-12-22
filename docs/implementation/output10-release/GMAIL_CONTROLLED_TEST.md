# Jednokratni Gmail test — pripremljen postupak, nije započet

`GMAIL_REAL_ACCEPTANCE=BLOCKED`. Ne postoji potvrđen, lično odobren compose
grant za ovu probu niti odobren aktivan servisni host sa tim spoljnim pristupom.
Postojeći CONNECT_ONLY/readonly nalog ne menja se. Nisu čitani postojeći tokeni.

Lokalna implementacija `scripts/output10_lab/gmail_oauth.py` podržava standardni
Google authorization-code tok sa state-om, PKCE S256, vezom za aktuelni serverski
identitet/sesiju, ograničenim trajanjem i privatnim TokenCipher omotačem.
`router(issuer,current_actor,auth_storage_key=...)` montira se **isključivo u već
odobrenom izolovanom hostu**; `current_actor` mora ponovo proveriti stvarni
GoTrue identitet/sesiju. `api.py` ga ne registruje. HTML koristi već uspostavljenu
V2 sesiju; callback uklanja query iz adrese, ne reflektuje code/state u HTML i
vraća ih samo istom opener origin-u. Nema prihvatanja koda/tokena u chatu.

Operater pre probe potvrđuje postojeći Google OAuth web client, test-user listu,
tačan registrovan redirect `http://127.0.0.1:<odobren-port>/__output10/oauth/callback`,
privatne client/key reference, tačan Vindex UID i očekivani testni email.
Ne kreira se novi projekat, ne šire tuđi tokeni i ne podrazumeva besplatna ili
odobrena produkciona verifikacija. Host i browser moraju koristiti isti odobren
lokalni origin i isti postojeći V2 Auth storage key; ne povezivati ga sa produkcijom.
Koristiti čist privatni browser profil i nov odobren lokalni origin bez aktivnog
service-worker kontrolera. Access log za callback query mora biti isključen kao
u postojećem launcher-u; HTML već daje no-store/no-referrer/CSP. Stari offline
keš i produkcioni auth/profile nisu kvalifikovana testna postavka.
Stanje se kreira jednom kroz `Issuer.fresh(...)` u novom privatnom direktorijumu
izvan repozitorijuma/evidence-a; `personal_approval` ostaje false dok Benjamin ne
odobri konkretnu probu. Za stvarni poziv potreban je posebno odobren uzak egress
postojećeg LAB-a. Sadašnji real-services launcher namerno ga zabranjuje i
koristi Google HTTP dvojnik; **njegovu mrežnu zaštitu ne isključivati radi testa**.

Tek posle tih potvrda: prijava kroz GoTrue/V2 → otvaranje
`/__output10/oauth/consent` → lični klik i Google saglasnost → isti prijavljeni
korisnik završava callback. Traženi skup je tačno `openid email gmail.compose`;
odbijen, širi, istekao ili tuđ grant nije uspeh. Google compose dopušta i slanje;
Vindexov adapter tehnički izlaže samo refresh/userinfo/drafts.create/drafts.get,
bez send/list/message rute. Grant se ne prosleđuje modelu.

Uspešan callback privatno čuva kratak, namenski omotač koji postojeći
`matter_gmail_transport.load_grant` zaista prihvata; browser dobija samo status.
Operater povezuje taj omotač sa private konfiguracijom **istog LAB-a**, ne Rendera.
Nepoznat exchange posle trajnog claim-a ostaje UNKNOWN posle restarta i ne
ponavlja se naslepo. Lično novo povezivanje nakon neuspeha je zaseban poznat korak,
ne automatski retry. Izgubljen odgovor posle COMPLETE vraća isti sačuvani status.

Kontrolisana acceptance proba: jedan sintetički predmet → sačuvana revizija2 →
DOCX → korisnički potvrđen primalac → jedan drafts.create → nezavisan drafts.get
po potvrđenom ID-ju. Porede se predmet, MIME i SHA-256 dekodiranog DOCX-a; nacrt
ostaje neslat. Kontrolisani gubitak potvrde se razrešava postojećim durable
attempt/readback ugovorom, bez drugog create-a. Dokaz sadrži samo ID/otiske,
brojeve create/read/send i status; bez raw MIME-a pravog naloga, tokena ili emaila.
Čišćenje privatnog granta/state-a i eventualno uklanjanje tog jednog nacrta i
opoziv saglasnosti moraju biti unapred deo konkretne odluke; ovde nisu izvršeni.

Testni issuer nije produkcioni onboarding. Višekorisnički consent, policy i
Google verification/prava/rotacija imaju zaseban prihvat. Bojanov stručni prihvat
takođe ostaje NOT_RUN.

Izvori: [Google web-server OAuth](https://developers.google.com/identity/protocols/oauth2/web-server),
[Gmail scopes](https://developers.google.com/workspace/gmail/api/auth/scopes).
