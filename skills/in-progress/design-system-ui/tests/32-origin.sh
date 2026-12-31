# Fremde Websites dürfen den lokalen Server weder bedienen noch auslesen
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
S="$BASE/api/workflow/suggest-params"
assert_contains "fremder Origin: 403"        403 "$(code -X POST "$S" -H 'Origin: https://boese.example' -d '{}')"
assert_contains "Origin null: 403"           403 "$(code -X POST "$S" -H 'Origin: null' -d '{}')"
assert_contains "eigener Origin: 200"        200 "$(code -X POST "$S" -H "Origin: $BASE" -d '{}')"
assert_contains "Programm ohne Origin: 200"  200 "$(code -X POST "$S" -d '{}')"
assert_contains "fremder Hostname: 403"      403 "$(code "$BASE/health" -H 'Host: boese.example')"
assert_contains "IP-Adresse als Host: 200"   200 "$(code "$BASE/health" -H 'Host: 192.168.1.5:8000')"
case "$(curl -si "$BASE/api/settings")" in *Access-Control*) bad "kein CORS-Header";; *) ok "kein CORS-Header";; esac
