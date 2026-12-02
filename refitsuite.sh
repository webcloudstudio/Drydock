set -x
rm -Rf  ~/projects/drydock/uat/FxRates_RefitSuite/runs/*
clear
drydock uat FxRates_RefitSuite --uat-root "$PWD/uat"  --original-run "$PWD/uat/FxRates/runs/20261105.034406"
echo "program completed at $(date '+%Y-%m-%d %H:%M:%S %Z')"
