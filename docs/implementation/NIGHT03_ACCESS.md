# NIGHT03 — agentski 403

Osnovica bd7a144b / e08b880c. Native PG17 proba primenjuje iste kanonske SQL fajlove kao service bootstrap. Stari payload profila (samo id/email) daje subscription_type=basic, multi_agent.minimum_plan=professional; stvarni PermissionService vraća 403 i tačan razlog o Professional tarifi. Professional samo za owner daje ALLOW, opoziv/istek 403, kill-switch 503. Svi privatni resursi su očišćeni; nula neočekivanih izlaznih poziva.

Dokaz: night-03/evidence/A-native/a8f8cd1746f544228da2eb699cca3ca8/manifest.json. Granica je eksplicitna: stvarni PG/kanonski SQL/autorizacioni kod, sintetički identitet i native SQL transport; nije GoTrue/PostgREST ili sačuvan nacrt PASS. Novi service fixture daje postojeći minimalni Professional entitlement samo owner-u, 200 sintetičkih kredita po prethodnom r13 ugovoru, čuva policy/profile readback i realne negativne HTTP probe. Model je i dalje deklarisan dvojnik; poslovna ruta, PermissionService i RLS nisu menjani.

Dodata je trajna evidencija odbijanja i ingress-progress na eksplicitnoj output listi, uključujući FAIL. Novi pravi ciklusi ostaju NOT_RUN: read-only Docker probe sa zasebnim praznim config-om daje lokalni pipe timeout od 8 s. Nema pokretanja tuđih resursa ili instalacije novog servisa. Udaljeni CI zahteva zasebno odobrenje konačnog SHA-a.

