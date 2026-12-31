# yt-dlp und Modell durch Attrappen ersetzt: prüft Untertitel-Auswertung und HTML-Übernahme
BOUT="$("$PY" tests/build_fakes.py 2>&1)"
assert_contains "Video + Modell (Attrappen)" "build-fakes ok" "$BOUT"
