"""Local Mock-to-Outbox-to-Console end-to-end test."""

from __future__ import annotations

import io
import json

import pytest
from idp_config import EdgeRuntimeConfig
from idp_edge_agent import EdgeAgent
from idp_edge_agent.publisher import ConsolePublisher


@pytest.mark.asyncio
async def test_mock_reliable_loop_and_restart_sequence(
    tmp_path,
    example_config: EdgeRuntimeConfig,
) -> None:
    first_output = io.StringIO()
    agent = EdgeAgent(example_config, data_dir=tmp_path)
    agent.publisher = ConsolePublisher(agent.store, stream=first_output)
    try:
        await agent.run_cycles(2)
        first_counter = agent.store.sequence_counter()
        assert first_counter == 6
        assert agent.store.status_counts()["SENT"] == 4
    finally:
        agent.close()

    payloads = [json.loads(line) for line in first_output.getvalue().splitlines() if line.strip()]
    assert len(payloads) == 4
    sequences = [sample["sequence"] for payload in payloads for sample in payload["samples"]]
    assert sequences == list(range(1, 7))

    second_output = io.StringIO()
    restarted = EdgeAgent(example_config, data_dir=tmp_path)
    restarted.publisher = ConsolePublisher(restarted.store, stream=second_output)
    try:
        await restarted.run_cycles(1)
        assert restarted.store.sequence_counter() == 9
    finally:
        restarted.close()
    restarted_sequences = [
        sample["sequence"]
        for line in second_output.getvalue().splitlines()
        for sample in json.loads(line)["samples"]
    ]
    assert restarted_sequences == [7, 8, 9]
