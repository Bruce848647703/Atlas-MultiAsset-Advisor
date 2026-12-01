.PHONY: demo test lint eval sft chat api dashboard dashboard-host docker-build docker-run kairos-lab rebalance brief evolve evolve-daemon evolve-daemon-stop
TOKEN ?=

demo:            ## offline tri-strata demo -> examples/demo_outputs/
	python3 scripts/run_demo.py

test:            ## unit + integration tests
	python3 -m pytest tests/ -q

lint:            ## static checks (pip install -r requirements-dev.txt)
	python3 -m ruff check .

eval:            ## compliance gate over curated investor cases
	python3 training/eval/eval_suite.py

sft:             ## generate SFT conversations for local fine-tuning
	python3 training/generate_sft_data.py --n 400 --out training/sft_data/train.jsonl

chat:            ## interactive CLI (LLM if key set, else offline pipeline)
	python3 -m invest_agent.cli

api:             ## FastAPI service on 127.0.0.1:8000
	python3 -m uvicorn api.main:app --host 127.0.0.1 --port 8000

dashboard:       ## streamlit UI on 127.0.0.1:8501 (pip install streamlit)
	python3 -m streamlit run dashboard/app.py

dashboard-host:  ## streamlit UI on all interfaces (requires TOKEN=<secret>)
	@test -n "$(TOKEN)" || { echo "error: TOKEN is required, e.g. make dashboard-host TOKEN='s3cret'"; exit 1; }
	ATLAS_ACCESS_TOKEN='$(TOKEN)' python3 -m streamlit run dashboard/app.py \
		--server.address 0.0.0.0 --server.port 8501 --server.headless true

docker-build:    ## build the non-root runtime image
	docker build -t atlas-multiasset-advisor .

kairos-lab:      ## run the Kairos 106-strategy lab (sibling repos)
	python3 scripts/kairos_strategy_lab.py --top 20

rebalance:       ## drift check (TARGET=plan.json CURRENT=weights.json [VALUE=1000000])
	@test -n "$(TARGET)" -a -n "$(CURRENT)" || { echo "error: TARGET and CURRENT are required"; exit 1; }
	python3 scripts/rebalance_check.py --target '$(TARGET)' --current '$(CURRENT)' --value '$(or $(VALUE),1000000)'

brief:           ## daily brief (CAPITAL=... [HOLDINGS=holdings.csv] [OUT=brief.md])
	python3 scripts/daily_brief.py --capital '$(or $(CAPITAL),300000)' \
		$(if $(HOLDINGS),--holdings '$(HOLDINGS)') $(if $(OUT),--out '$(OUT)')

docker-run:      ## run the image (requires TOKEN=<secret>)
	@test -n "$(TOKEN)" || { echo "error: TOKEN is required, e.g. make docker-run TOKEN='s3cret'"; exit 1; }
	docker run --rm -p 127.0.0.1:8501:8501 \
		-e ATLAS_ACCESS_TOKEN='$(TOKEN)' atlas-multiasset-advisor

evolve:          ## one factor-learning cycle (foreground)
	python3 scripts/evolution_daemon.py --once

evolve-daemon:   ## start the autonomous learning daemon (background, 6h cycle)
	mkdir -p data && nohup python3 scripts/evolution_daemon.py --interval-hours 6 \
		>> data/evolution_daemon.log 2>&1 & echo "daemon pid $$!"

evolve-daemon-stop:  ## stop the autonomous learning daemon
	-pkill -f "evolution_daemon.py"
