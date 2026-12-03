cd ~/projects/drydock/uat

missing=0
for d in */; do
	if ! git -C "$d" remote get-url origin &>/dev/null; then
		echo "ERROR: $d has no git remote" >&2
		missing=1
	fi
done
[ $missing -eq 0 ] || exit 1

for d in */; do
	cd ~/projects/drydock/uat/$d
	# Park run .git stores while staging so runs are committed as files, not gitlinks.
	PYTHONPATH=~/projects/drydock/src python3 -c 'from pathlib import Path; from drydock.uat_git import checkpoint_kit_repository; checkpoint_kit_repository(Path.cwd(), "auto-push")' || exit 1
	echo "$d committed"
	git push -q || exit 1
	echo "$d pushed"
done
