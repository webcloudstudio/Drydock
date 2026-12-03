#                       Claude  Codex
# CommonMark            Y
for model in `echo haiku luna`
do
	for project in `echo CommonMark CsvStat DrydockStats DupFind FxRates LayersTesting Quakes ReadingList Toml jq`
	do
		echo $model $project
	done
done

# TEST REFITS
LAST_FX_RUN="$(ls -tr "$PWD/uat/FxRates/runs" | tail -1)"
drydock uat FxRates_RefitTest --uat-root "$PWD/uat"  --original-run "$PWD/uat/FxRates/runs/$LAST_FX_RUN"

exit
#drydock uat resume CommonMark --run 20261025.023211 --repair-attempts 21 --model luna
#drydock uat jq --model luna
#drydock uat fxrates --model luna
#drydock uat fxrates --model luna
#drydock uat CsvStat --model claude-haiku-5-5 --plan-override-model sonnet
#drydock uat DrydockStats --model claude-haiku-5-5 --plan-override-model sonnet
#drydock uat DupFind --model claude-haiku-5-5 --plan-override-model sonnet
#drydock uat FxRates --model claude-haiku-5-5 --plan-override-model sonnet
#drydock uat LayersTesting --model claude-haiku-5-5 --plan-override-model sonnet
#drydock uat jq --model claude-haiku-5-5 --plan-override-model sonnet
