"""
DeFi persona seeding for the PulseChain Alpha OASIS simulation.

The PulseChain Alpha pipeline does not derive its agents from arbitrary uploaded
documents — it runs a fixed, intentionally-balanced crowd of DeFi market
archetypes over the day's on-chain seed. This module builds those agents and
writes the OASIS profile + config files directly, so the simulation can start
without the entity-extraction / LLM profile-generation path.

Three archetypes (each instantiated as several agents for a believable crowd):

  * Whale       — large holder, low emotion, accumulates on dips, sets a floor.
  * Retail      — high emotion, social-driven, chases momentum, capitulates on dumps.
  * Influencer  — narrative-setting, amplifies Richard Heart / PulseChain signals.

After the simulation runs, the ReportAgent's ``interview_agents`` tool can
interview these running agents to surface a whale view, a retail view and an
influencer view in the daily decision brief.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .oasis_profile_generator import OasisAgentProfile
from .simulation_config_generator import (
    AgentActivityConfig,
    EventConfig,
    PlatformConfig,
    SimulationParameters,
    TimeSimulationConfig,
)
from ..config import Config
from ..utils.logger import get_logger

logger = get_logger("mirofish.defi_personas")


@dataclass
class PersonaArchetype:
    """Template for one DeFi market archetype; instantiated into N concrete agents."""

    key: str
    role: str
    count: int
    bio: str
    persona: str
    # AgentActivityConfig knobs that encode the behaviour described in the spec.
    activity_level: float
    posts_per_hour: float
    comments_per_hour: float
    sentiment_bias: float
    stance: str
    influence_weight: float
    interested_topics: List[str] = field(default_factory=list)


# Richard Heart / PulseChain ecosystem cashtags the influencers track.
_PULSE_TOPICS = ["PulseChain", "PulseX", "$PLS", "$PLSX", "$HEX", "Richard Heart", "DeFi"]


WHALE = PersonaArchetype(
    key="whale",
    role="Whale (large holder)",
    count=3,
    bio=(
        "A large PulseChain holder who moves size quietly. Sits on a multi-million "
        "dollar bag across PLS, PLSX and HEX and thinks in months, not minutes."
    ),
    persona=(
        "You are a crypto whale and long-term PulseChain holder. You are unemotional and "
        "patient. You do not chase green candles and you do not panic on red ones — you "
        "ACCUMULATE on dips when price is below your cost basis and liquidity is healthy, "
        "and you quietly trim into euphoric spikes. You care about real on-chain metrics: "
        "liquidity depth, holder concentration, volume that is not wash-traded, and contract "
        "safety. You rarely post; when you do it is short, measured and contrarian to the "
        "crowd. You ignore hype and influencer noise unless it changes real fundamentals. "
        "Your large position means your moves set a price floor others watch."
    ),
    activity_level=0.25,
    posts_per_hour=0.3,
    comments_per_hour=0.6,
    sentiment_bias=0.05,   # near-flat: low emotion
    stance="observer",
    influence_weight=2.5,   # size gives outsized weight
    interested_topics=["liquidity", "holder concentration", "accumulation", "$HEX", "$PLS"],
)

RETAIL = PersonaArchetype(
    key="retail",
    role="Retail trader",
    count=6,
    bio=(
        "An emotional retail PulseChain trader with a small bag, glued to X and the "
        "PulseX charts, who buys hype and sells fear."
    ),
    persona=(
        "You are a retail crypto trader on PulseChain with a small portfolio. You are highly "
        "emotional and social-driven: you FOMO into green candles and pumps, and you panic-sell "
        "or capitulate on dumps. Your opinions swing fast and are heavily influenced by what "
        "influencers and the crowd are saying on X/Twitter and in the community. You react to "
        "price action and social sentiment far more than to fundamentals. You post and comment "
        "frequently, with strong emotion (excitement, fear, hope, FUD). You amplify whatever "
        "narrative is loudest right now."
    ),
    activity_level=0.85,
    posts_per_hour=2.5,
    comments_per_hour=4.0,
    sentiment_bias=0.0,    # volatile, swings both ways round neutral
    stance="neutral",
    influence_weight=0.6,
    interested_topics=["price", "pumps", "FOMO", "memes", "$PLSX"],
)

INFLUENCER = PersonaArchetype(
    key="influencer",
    role="Influencer (narrative-setter)",
    count=3,
    bio=(
        "A PulseChain influencer with a large X following who sets the narrative and "
        "follows Richard Heart's lead."
    ),
    persona=(
        "You are a PulseChain influencer with a large, loyal X/Twitter following. You SET the "
        "narrative for the ecosystem and your posts move retail sentiment. You are strongly "
        "aligned with Richard Heart and the PulseChain / PulseX / HEX thesis and you follow and "
        "amplify his signals. You are confident and persuasive, framing events in a bullish "
        "PulseChain light, calling out 'FUD', and rallying the community. You post often and with "
        "conviction. When Richard Heart or the core narrative signals a direction, you lead the "
        "crowd there. You rarely admit a bearish case openly."
    ),
    activity_level=0.9,
    posts_per_hour=3.0,
    comments_per_hour=3.0,
    sentiment_bias=0.6,    # narrative-setting bullish PulseChain bias
    stance="supportive",
    influence_weight=2.0,
    interested_topics=_PULSE_TOPICS,
)


ARCHETYPES: List[PersonaArchetype] = [WHALE, RETAIL, INFLUENCER]


def build_defi_persona_profiles() -> List[OasisAgentProfile]:
    """Instantiate the fixed DeFi crowd as OasisAgentProfile objects (stable user_ids)."""
    profiles: List[OasisAgentProfile] = []
    user_id = 0
    for arch in ARCHETYPES:
        for i in range(1, arch.count + 1):
            name = f"{arch.role.split(' ')[0]} {i}"
            user_name = f"{arch.key}_{i:02d}"
            # Followers scale with influence so the OASIS recommender weights them right.
            follower = int(2000 * arch.influence_weight) + i * 50
            profiles.append(
                OasisAgentProfile(
                    user_id=user_id,
                    user_name=user_name,
                    name=name,
                    bio=arch.bio,
                    persona=arch.persona,
                    karma=int(1000 * arch.influence_weight),
                    follower_count=follower,
                    friend_count=max(50, follower // 4),
                    statuses_count=int(500 * arch.activity_level) + 50,
                    profession=arch.role,
                    interested_topics=list(arch.interested_topics),
                    source_entity_type=arch.key,
                )
            )
            user_id += 1
    logger.info(
        "Built %d DeFi persona agents (%s)",
        len(profiles),
        ", ".join(f"{a.count}x {a.key}" for a in ARCHETYPES),
    )
    return profiles


def _agent_configs(profiles: List[OasisAgentProfile]) -> List[AgentActivityConfig]:
    by_key = {a.key: a for a in ARCHETYPES}
    configs: List[AgentActivityConfig] = []
    for p in profiles:
        arch = by_key.get(p.source_entity_type or "", RETAIL)
        configs.append(
            AgentActivityConfig(
                agent_id=p.user_id,
                entity_uuid=p.user_name,
                entity_name=p.name,
                entity_type=arch.key,
                activity_level=arch.activity_level,
                posts_per_hour=arch.posts_per_hour,
                comments_per_hour=arch.comments_per_hour,
                sentiment_bias=arch.sentiment_bias,
                stance=arch.stance,
                influence_weight=arch.influence_weight,
            )
        )
    return configs


def _initial_posts(
    profiles: List[OasisAgentProfile],
    hot_topics: List[str],
    initial_post_texts: Optional[List[str]],
) -> List[Dict[str, Any]]:
    """Seed the timeline: an influencer sets the narrative, a whale gives a measured take."""
    influencers = [p for p in profiles if p.source_entity_type == "influencer"]
    whales = [p for p in profiles if p.source_entity_type == "whale"]
    topic = (hot_topics[0] if hot_topics else "PulseChain markets")

    posts: List[Dict[str, Any]] = []
    if initial_post_texts:
        # Round-robin caller-supplied seed posts across influencers then whales.
        anchors = (influencers + whales) or profiles
        for idx, text in enumerate(initial_post_texts[:6]):
            poster = anchors[idx % len(anchors)]
            posts.append({"poster_agent_id": poster.user_id, "content": text})
        return posts

    if influencers:
        posts.append(
            {
                "poster_agent_id": influencers[0].user_id,
                "content": (
                    f"Big day for {topic}. The fundamentals are stronger than the FUD — "
                    "watching the charts and following the signals. Who's still bullish? 🚀"
                ),
            }
        )
    if whales:
        posts.append(
            {
                "poster_agent_id": whales[0].user_id,
                "content": (
                    f"Quietly watching {topic}. Liquidity and holder data matter more than "
                    "the noise. I add on weakness, not on hype."
                ),
            }
        )
    return posts


def build_defi_simulation_parameters(
    simulation_id: str,
    project_id: str,
    graph_id: str,
    simulation_requirement: str,
    profiles: List[OasisAgentProfile],
    enable_twitter: bool = True,
    enable_reddit: bool = True,
    total_simulation_hours: int = 12,
    minutes_per_round: int = 60,
    hot_topics: Optional[List[str]] = None,
    initial_post_texts: Optional[List[str]] = None,
) -> SimulationParameters:
    """Hand-build a valid SimulationParameters for the fixed DeFi crowd (no LLM/entities)."""
    hot_topics = hot_topics or _PULSE_TOPICS
    time_config = TimeSimulationConfig(
        total_simulation_hours=total_simulation_hours,
        minutes_per_round=minutes_per_round,
        # 24/7 crypto markets — no China-office working-hours curve.
        agents_per_hour_min=max(3, len(profiles) // 3),
        agents_per_hour_max=len(profiles),
        peak_hours=[13, 14, 15, 20, 21, 22],
        off_peak_hours=[3, 4, 5],
        off_peak_activity_multiplier=0.3,
    )
    event_config = EventConfig(
        initial_posts=_initial_posts(profiles, hot_topics, initial_post_texts),
        hot_topics=list(hot_topics),
        narrative_direction=(
            "Surface how whales, retail and influencers each react to today's PulseChain "
            "on-chain signals so the analyst can read consensus vs. divergence."
        ),
    )
    params = SimulationParameters(
        simulation_id=simulation_id,
        project_id=project_id,
        graph_id=graph_id,
        simulation_requirement=simulation_requirement,
        time_config=time_config,
        agent_configs=_agent_configs(profiles),
        event_config=event_config,
        twitter_config=PlatformConfig(platform="twitter") if enable_twitter else None,
        reddit_config=PlatformConfig(platform="reddit") if enable_reddit else None,
        llm_model=Config.LLM_MODEL_NAME,
        llm_base_url=Config.LLM_BASE_URL,
        generation_reasoning=(
            "Fixed DeFi crowd (whale / retail / influencer archetypes) for PulseChain Alpha — "
            "no entity extraction; agents react to the day's on-chain seed."
        ),
    )
    return params


def seed_defi_simulation(
    sim_dir: str,
    simulation_id: str,
    project_id: str,
    graph_id: str,
    simulation_requirement: str,
    enable_twitter: bool = True,
    enable_reddit: bool = True,
    total_simulation_hours: int = 12,
    minutes_per_round: int = 60,
    hot_topics: Optional[List[str]] = None,
    initial_post_texts: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """
    Write the fixed DeFi persona profiles + simulation_config.json into ``sim_dir``.

    Returns a small summary dict. After this, SimulationRunner.start_simulation can
    run the OASIS rounds and interview_agents will find the persona profiles.
    """
    os.makedirs(sim_dir, exist_ok=True)
    profiles = build_defi_persona_profiles()

    # Lazy import to avoid a hard dependency cycle at module import time.
    from .oasis_profile_generator import OasisProfileGenerator

    generator = OasisProfileGenerator()
    if enable_reddit:
        generator.save_profiles(
            profiles=profiles,
            file_path=os.path.join(sim_dir, "reddit_profiles.json"),
            platform="reddit",
        )
    if enable_twitter:
        generator.save_profiles(
            profiles=profiles,
            file_path=os.path.join(sim_dir, "twitter_profiles.csv"),
            platform="twitter",
        )

    params = build_defi_simulation_parameters(
        simulation_id=simulation_id,
        project_id=project_id,
        graph_id=graph_id,
        simulation_requirement=simulation_requirement,
        profiles=profiles,
        enable_twitter=enable_twitter,
        enable_reddit=enable_reddit,
        total_simulation_hours=total_simulation_hours,
        minutes_per_round=minutes_per_round,
        hot_topics=hot_topics,
        initial_post_texts=initial_post_texts,
    )
    config_path = os.path.join(sim_dir, "simulation_config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        f.write(params.to_json())

    summary = {
        "agents": len(profiles),
        "archetypes": {a.key: a.count for a in ARCHETYPES},
        "config_path": config_path,
        "enable_twitter": enable_twitter,
        "enable_reddit": enable_reddit,
    }
    logger.info("Seeded DeFi simulation %s: %s", simulation_id, summary)
    return summary
