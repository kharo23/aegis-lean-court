.PHONY: verify benchmark video dashboard clean

verify:
	.venv/bin/ruff format --check src tests
	.venv/bin/ruff check .
	mypy src/go2_chaos_arena
	PYTHONPATH=src .venv/bin/python -m pytest -q
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.cli negative-controls
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.cli cyberwave-verify
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.cli cyberwave-sync --out artifacts/court_3d/cyberwave_sync_evidence.json
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.cli redteam-suite --out artifacts/court_3d/redteam_report.json
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.cli export-telemetry --out artifacts/court_3d/foxglove_telemetry.jsonl

benchmark:
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.cli court-benchmark --seeds 50 --out artifacts/court_3d

video:
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.video_director
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.media_assets

dashboard:
	PYTHONPATH=src .venv/bin/python -m go2_chaos_arena.cli dashboard --out artifacts/court_3d/aegis_dashboard.html

clean:
	rm -rf artifacts .pytest_cache .ruff_cache
