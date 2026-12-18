"""Phase 2 Voice Acceptance Gate benchmark: 30 utterances (10 EN, 10 TE, 10 mixed) + interruptions.

Synthesizes realistic test audio via Piper EN/TE voices (adding noise to designated noisy cases),
runs VEDA's real BilingualSTTAdapter + PiperTTSAdapter + optional live Ollama gemma3:4b, and
records STT accuracy, intent match, latency percentiles, RAM RSS, and interruption speed.
"""

import asyncio
import os
import statistics
import time
import numpy as np
import psutil

from backend.app.adapters.stt import BilingualSTTAdapter, FasterWhisperSTTAdapter, IndicConformerSTTAdapter
from backend.app.adapters.tts import PiperTTSAdapter
from backend.app.agents.orchestrator import ChatOrchestrator
from backend.app.config import get_settings
from backend.app.voice.audio import TARGET_SAMPLE_RATE, float32_to_pcm16, normalize_pcm16, pcm16_to_float32
from backend.app.voice.pipeline import VoiceRegistry, VoiceSessionController

UTTERANCES: list[tuple[str, str, list[str], bool]] = [
    # 10 English (names, numbers, dates, noisy)
    ("en", "Introduce yourself as VEDA.", ["veda"], False),
    ("en", "Schedule a meeting with Ravi tomorrow at nine AM.", ["ravi", "tomorrow", "meeting"], False),
    ("en", "Remind me on December twenty fifth to call Ananya.", ["december", "ananya", "call"], False),
    ("en", "What tasks are pending for today?", ["tasks", "pending", "today"], False),
    ("en", "Add buy one hundred fifty pages notebook to my list.", ["notebook", "list"], False),
    ("en", "Check if I am free at four thirty PM.", ["free", "four"], False),
    ("en", "Summarize my study plan for Monday.", ["study", "monday"], False),
    ("en", "Read the latest message from Kiran.", ["kiran", "message"], False),
    ("en", "Set a morning alarm for six fifteen AM.", ["alarm", "morning"], True),
    ("en", "What is the weather update for Hyderabad today?", ["hyderabad", "weather"], True),
    # 10 Telugu (names, numbers, dates, noisy)
    ("te", "నమస్కారం వేదా, మీరు ఎవరు?", ["నమస్కారం", "వేదా"], False),
    ("te", "రేపు ఉదయం తొమ్మిది గంటలకు రవి తో మీటింగ్ ఉంది.", ["రేపు", "రవి", "మీటింగ్"], False),
    ("te", "డిసెంబర్ ఇరవై ఐదున అనన్యకు ఫోన్ చేయాలి.", ["అనన్య", "ఫోన్"], False),
    ("te", "ఈ రోజు నా పనులు ఏమిటో చెప్పు.", ["రోజు", "పనులు"], False),
    ("te", "సోమవారం సాయంత్రం నాలుగు గంటలకు ఖాళీ ఉందా?", ["సోమవారం", "నాలుగు"], False),
    ("te", "నా చదువు ప్రణాళిక గురించి సంక్షిప్తంగా చెప్పు.", ["చదువు", "ప్రణాళిక"], False),
    ("te", "కిరణ్ పంపిన సందేశం చదువు.", ["కిరణ్", "సందేశం"], False),
    ("te", "ఉదయం ఆరు గంటలకు రిమైండర్ పెట్టు.", ["ఉదయం", "ఆరు"], False),
    ("te", "హైదరాబాద్ లో వాతావరణం ఎలా ఉంది?", ["హైదరాబాద్", "వాతావరణం"], True),
    ("te", "నూట యాభై రూపాయలు ఖర్చు రాసుకో.", ["నూట", "రూపాయలు"], True),
    # 10 Mixed Tenglish (code-switched)
    ("mixed", "రేపు morning nine AM కి Ravi తో meeting గుర్తు చేయి.", ["రేపు", "రవి", "మీటింగ్"], False),
    ("mixed", "నా Gmail inbox లో unread emails ఉన్నాయా?", ["మెయిల్", "ఉన్నాయా", "gmail"], False),
    ("mixed", "December twenty fifth కి Ananya birthday reminder పెట్టు.", ["అనన్య", "రిమైండర్", "december"], False),
    ("mixed", "ఈ రోజు evening five PM కి study session start చెయ్యాలి.", ["రోజు", "స్టడీ", "study"], False),
    ("mixed", "Kiran కి WhatsApp draft reply తయారు చేయి.", ["కిరణ్", "వాట్స్", "డ్రాఫ్ట్", "whatsapp"], False),
    ("mixed", "Monday morning ten AM కి doctor appointment ఉంది.", ["అప్పాయింట్మెంట్", "డాక్టర్", "monday"], False),
    ("mixed", "నా tasks list లో high priority items చూపించు.", ["టాస్క్", "లిస్ట్", "priority"], False),
    ("mixed", "Next week exam schedule prepare చేయడానికి సహాయం చేయి.", ["ఎగ్జామ్", "సహాయం", "exam"], False),
    ("mixed", "Phone calls summary ఒకసారి చెప్పు.", ["ఫోన్", "కాల్స్", "summary"], True),
    ("mixed", "Five hundred rupees budget note save చేసుకో.", ["రూపాయ", "బడ్జెట్", "budget"], True),
]


def add_noise(pcm16: bytes, snr_level: float = 0.015) -> bytes:
    arr = pcm16_to_float32(pcm16)
    rng = np.random.default_rng(42)
    noisy = arr + rng.normal(0.0, snr_level, size=arr.shape).astype(np.float32)
    return float32_to_pcm16(noisy)


def matches_any_intent(text: str, cues: list[str]) -> bool:
    low = text.lower()
    return any(c.lower() in low for c in cues)


async def main() -> None:
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
    proc = psutil.Process(os.getpid())
    settings = get_settings()

    whisper = FasterWhisperSTTAdapter(model_name=settings.whisper_model)
    indic = IndicConformerSTTAdapter(repo_id=settings.indic_stt_repo)
    stt = BilingualSTTAdapter(whisper=whisper, indic=indic)
    tts = PiperTTSAdapter(
        models_dir=settings.piper_models_dir,
        en_voice=settings.tts_en_voice,
        te_voice=settings.tts_te_voice,
    )
    orch = ChatOrchestrator(settings)
    ollama_up = await orch.ollama_reachable()
    print(f"Ollama reachable: {ollama_up} (model={settings.llm_model})", flush=True)

    stt_latencies: list[float] = []
    tts_latencies: list[float] = []
    e2e_latencies: list[float] = []
    hits = {"en": 0, "te": 0, "mixed": 0}
    totals = {"en": 0, "te": 0, "mixed": 0}

    for idx, (lang, phrase, cues, noisy) in enumerate(UTTERANCES, 1):
        syn = await tts.synthesize(phrase, locale="auto")
        pcm16 = normalize_pcm16(syn.pcm16, syn.sample_rate, TARGET_SAMPLE_RATE)
        if noisy:
            pcm16 = add_noise(pcm16)

        stt_res = await stt.transcribe(pcm16, TARGET_SAMPLE_RATE, language=lang)  # type: ignore[arg-type]
        ok = matches_any_intent(stt_res.text, cues)
        totals[lang] += 1
        if ok:
            hits[lang] += 1
        stt_latencies.append(stt_res.latency_ms)

        # Measure TTS response synthesis latency on a sample reply
        tts_probe = await tts.synthesize(
            "సరే, గుర్తు పెట్టుకున్నాను." if lang != "en" else "Okay, I have noted that.",
            locale="auto",
        )
        tts_latencies.append(tts_probe.latency_ms)

        # Measure full E2E first-audible latency on first 3 turns (1 per lang) if Ollama is running
        if ollama_up and idx in (1, 11, 21):
            t0 = time.perf_counter()
            from backend.app.schemas import ChatRequest

            chat_res = await orch.handle_chat(
                ChatRequest(session_id="bench30", text=stt_res.text or phrase, language=lang),  # type: ignore[arg-type]
                correlation_id=f"b30-{idx}",
            )
            first_sentence = chat_res.response.split(".")[0].split("!")[0]
            _ = await tts.synthesize(first_sentence, locale="auto")
            e2e_ms = (time.perf_counter() - t0) * 1000.0 + stt_res.latency_ms
            e2e_latencies.append(e2e_ms)
            print(f"[{idx:02d}/{lang}] E2E={e2e_ms:.0f}ms | STT='{stt_res.text}'", flush=True)
        else:
            print(f"[{idx:02d}/{lang}] ok={ok} noisy={noisy} stt={stt_res.latency_ms:.0f}ms -> {stt_res.text}", flush=True)

    # Interruption latency benchmark (5 runs)
    cancel_times: list[float] = []
    vreg = VoiceRegistry(stt_providers={"mock": stt}, tts_providers={"mock": tts})
    for _ in range(5):
        ctrl = VoiceSessionController(
            settings=settings,
            orchestrator=orch,
            voice_registry=vreg,
            emit=lambda _m: asyncio.sleep(0),
        )
        t_c = time.perf_counter()
        await ctrl.cancel(reason="bench_interrupt")
        cancel_times.append((time.perf_counter() - t_c) * 1000.0)
        await ctrl.close()

    total_hits = sum(hits.values())
    total_cnt = sum(totals.values())
    print("\n=== VOICE ACCEPTANCE GATE SUMMARY ===", flush=True)
    print(f"Intent/Keyword Match: {total_hits}/{total_cnt} ({100*total_hits/total_cnt:.1f}%)", flush=True)
    for k in ("en", "te", "mixed"):
        print(f"  {k:5s}: {hits[k]}/{totals[k]}", flush=True)
    print(f"STT latency median={statistics.median(stt_latencies):.1f}ms | p95={sorted(stt_latencies)[int(len(stt_latencies)*0.95)]:.1f}ms", flush=True)
    print(f"TTS latency median={statistics.median(tts_latencies):.1f}ms | p95={sorted(tts_latencies)[int(len(tts_latencies)*0.95)]:.1f}ms", flush=True)
    if e2e_latencies:
        print(f"Live E2E (STT+Ollama+TTS) samples ms: {[round(x) for x in e2e_latencies]} (median={statistics.median(e2e_latencies):.0f}ms)", flush=True)
    print(f"Interruption cancel median={statistics.median(cancel_times):.2f}ms | max={max(cancel_times):.2f}ms", flush=True)
    print(f"Peak RSS={proc.memory_info().rss/1024/1024:.1f} MB", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
