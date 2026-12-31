# „Video nachbauen": Stile, Link-Prüfung, Bauanleitung, ehrliche Fehlanzeige (ohne Netz, ohne Modell)
bpost() { curl -s -X POST "$BASE/api/build/$1" -H 'Content-Type: application/json' -d "$2"; }
assert_contains "Stile: DkZ-Themes da"      '"id": "dkz:master"'  "$(curl -s "$BASE/api/build/styles")"
assert_contains "fremde Seite abgelehnt"    'YouTube-Videolink'   "$(bpost video '{"url":"https://example.com/watch?v=abcdefghijk"}')"
assert_contains "Option statt Link abgelehnt" 'YouTube-Videolink' "$(bpost video '{"url":"--exec=id"}')"
assert_contains "Anleitung enthält Wunsch"  'Ein Dashboard'       "$(bpost prompt '{"wish":"Ein Dashboard","style":"dkz:master"}')"
assert_contains "leere Anfrage abgelehnt"   '"ok": false'         "$(bpost prompt '{}')"
assert_contains "unbekannter Stil"          'Unbekannter Stil'    "$(bpost prompt '{"wish":"x","style":"md:gibtsnicht"}')"
assert_contains "GET /buildstudio.js"       'BuildStudio'         "$(curl -s "$BASE/buildstudio.js")"
assert_contains "GET /glfx.js"              'GlFx'                "$(curl -s "$BASE/glfx.js")"
