# Bauen ohne KI: alle Vorlagen, Lesbarkeit in jedem Stil, kein eingeschleustes HTML
POUT="$("$PY" tests/pagekit_check.py 2>&1)"
assert_contains "pagekit: Vorlagen, Kontrast, Escaping" "pagekit ok" "$POUT"
assert_contains "Sofort bauen über die API" '"template": "dashboard"' "$(curl -s -X POST "$BASE/api/build/instant" -H 'Content-Type: application/json' -d '{"wish":"Dashboard\n- A: 1"}')"
