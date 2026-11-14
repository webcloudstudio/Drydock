set -x
rm -Rf  /mnt/c/Users/barlo/projects/drydock/uat/FxRates_RefitTest/runs/*
clear
drydock uat FxRates_RefitTest --uat-root "$PWD/uat"  --original-run "$PWD/uat/FxRates/runs/20261105.034406"
