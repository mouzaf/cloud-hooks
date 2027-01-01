Draai de check in een schone checkout van main, niet in de werkmap van de sessie (zo blijft de werkmap onaangeroerd en draait de check precies op de inhoud van main):
d=$(mktemp -d) && git clone -q --depth 1 --branch main https://github.com/mouzaf/cloud-hooks "$d/repo" && cd "$d/repo"
python3 harness-watch/project_check.py --tools <namen> > "$d/uitvoer.json"; rc=$?; cat "$d/uitvoer.json"; echo "exitcode: $rc"
Vervang <namen> door de namen van álle tools in je eigen toollijst, inclusief de uitgestelde (deferred) tools, letterlijk overgenomen en gescheiden door spaties. Laat niets weg en voeg niets toe. Zet de volledige uitvoer en de exitcode in je antwoord.

Zet daarna de uitslag op main (Wanda heeft daar toestemming voor gegeven; alleen dit bestand). De taak "Harness-check cloud-hooks buiten project" leest het en mailt Wanda bij een probleem, omdat taken binnen een project geen mail kunnen sturen:
python3 - "$d/uitvoer.json" "$rc" > harness-watch/state/project_check.json <<'EOF'
import datetime, json, sys
try:
    out = json.load(open(sys.argv[1]))
except Exception as e:
    out = {'problems': [f'uitvoer van project_check.py onleesbaar: {e}']}
out['exitcode'] = int(sys.argv[2])
out['checked_at'] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
json.dump(out, sys.stdout, indent=2, ensure_ascii=False)
print()
EOF
git add harness-watch/state/project_check.json && git commit -q -m "project-check: uitslag dd-mm-jjjj" && git push -q origin HEAD:main
Gebruik als datum vandaag in Europe/Amsterdam. Meld in je antwoord of de push gelukt is. Ruim daarna de tijdelijke map op (rm -rf "$d") en wijzig of commit niets in de werkmap van de sessie.
