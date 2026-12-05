"""
SQLite Database Initialization & Sample Data Seeder for Debate Intelligence Hub.

Run directly to create or reset the local SQLite database:
    python init_db.py
    python init_db.py --reset
"""

import argparse
import os
import sys

import config
from database.db import (
    get_connection,
    init_schema,
    upsert_article,
    save_timeline_event,
    save_debate_analysis,
)

SAMPLE_ARTICLES = [
    # --- Storyline 1: Global AI Safety & Governance Accord (Multi-source + Timeline) ---
    {
        "title": "32 Nations Sign Geneva AI Safety Accord Requiring Pre-Deployment Audits",
        "source": "Reuters",
        "publish_date": "2026-11-18",
        "topic": "AI Governance",
        "url": "https://www.reuters.com/technology/geneva-ai-safety-accord-2026",
        "tags": ["AI Governance", "Regulation", "Geneva Summit", "Safety Audits"],
        "entities": ["Geneva", "United Nations", "European Union", "OECD", "AI Safety Accord"],
        "summary": "Delegates from 32 countries signed the Geneva AI Safety Accord on November 18, establishing shared pre-deployment evaluation standards for frontier AI models while leaving enforcement mechanisms to national regulators.",
        "content": (
            "GENEVA — Representatives from 32 nations signed the Geneva AI Safety Accord on November 18, 2026, "
            "committing to independent pre-deployment safety testing for frontier artificial intelligence systems. "
            "The United Nations Office for Digital Cooperation and the OECD published the 48-page framework following "
            "six months of technical negotiations. According to official summit documents, signatories agreed to share "
            "red-teaming benchmarks and incident reporting protocols within 12 months. However, industry executives "
            "warned that compliance costs could reach $120 million annually for mid-sized AI labs. Two delegates "
            "speaking on condition of anonymity said major powers remained divided over whether military AI models "
            "should fall under the voluntary transparency register."
        ),
    },
    {
        "title": "Geneva AI Deal hailed as milestone, but critics question lack of binding penalties",
        "source": "BBC",
        "publish_date": "2026-11-19",
        "topic": "AI Governance",
        "url": "https://www.bbc.com/news/technology/geneva-ai-deal-critics-2026",
        "tags": ["AI Governance", "Policy", "Civil Society", "Geneva Summit"],
        "entities": ["Geneva", "United Nations", "European Union", "OECD", "AI Safety Accord"],
        "summary": "BBC reports that while 32 nations backed the Geneva AI Safety Accord on November 18, civil society groups argue the absence of binding fines weakens accountability for technology firms.",
        "content": (
            "Thirty-two governments formally endorsed the Geneva AI Safety Accord on November 18, pledging common "
            "pre-deployment audits for high-capability AI models. The European Union welcomed the agreement as a "
            "global complement to its AI Act. Yet civil society researchers interviewed by BBC said the accord relies "
            "too heavily on voluntary disclosure and lacks enforceable financial penalties. Consumer advocacy groups "
            "estimated compliance costs for smaller developers at roughly $40 million across the sector, sharply lower "
            "than industry projections. The United Nations Office for Digital Cooperation stated that an independent "
            "review board will assess compliance progress in late 2027."
        ),
    },
    {
        "title": "Global South delegates push for compute access in Geneva AI talks",
        "source": "Al Jazeera",
        "publish_date": "2026-11-20",
        "topic": "AI Governance",
        "url": "https://www.aljazeera.com/news/2026/11/20/global-south-geneva-ai-talks",
        "tags": ["AI Governance", "Global South", "Digital Divide", "Geneva Summit"],
        "entities": ["Geneva", "United Nations", "African Union", "OECD", "AI Safety Accord"],
        "summary": "Al Jazeera highlights concerns from developing nations at the Geneva AI Safety Accord talks that strict testing rules without shared compute funding could widen the global technology gap.",
        "content": (
            "As 32 nations signed the Geneva AI Safety Accord on November 18, delegations from the African Union and "
            "Southeast Asia pressed wealthier states to pair safety audits with public computing infrastructure grants. "
            "Negotiators confirmed that the accord establishes shared pre-deployment safety evaluations coordinated with "
            "the OECD and United Nations. However, emerging-market policymakers emphasized that without technology transfer, "
            "regulatory standards could entrench monopolies held by a handful of multinational firms. Unconfirmed reports "
            "from closed-door working groups suggested a proposed $2 billion Global AI Capacity Fund was deferred until 2027."
        ),
    },
    {
        "title": "Tech stocks dip briefly after Geneva AI Accord outlines audit timelines",
        "source": "CNBC",
        "publish_date": "2026-11-21",
        "topic": "AI Governance",
        "url": "https://www.cnbc.com/2026/11/21/tech-stocks-geneva-ai-accord.html",
        "tags": ["AI Governance", "Markets", "Tech Industry", "Geneva Summit"],
        "entities": ["Geneva", "OECD", "Wall Street", "AI Safety Accord"],
        "summary": "CNBC focuses on market reactions to the 32-nation Geneva AI Safety Accord, noting analysts expect manageable short-term audit costs for large cloud providers but tighter timelines for startups.",
        "content": (
            "Major artificial intelligence and cloud computing equities edged lower on Friday before recovering, as "
            "investors digested the 32-nation Geneva AI Safety Accord signed on November 18. Wall Street analysts noted "
            "that large-cap technology companies already conduct internal red-teaming and can absorb the OECD-backed "
            "pre-deployment audit framework. Several venture capital partners estimated compliance overhead at $85 million "
            "for frontier labs, while unnamed sources familiar with the talks indicated that open-weight research models "
            "may receive a 24-month grace period."
        ),
    },
    {
        "title": "UN publishes draft framework ahead of Geneva AI Safety Summit",
        "source": "Associated Press",
        "publish_date": "2026-10-14",
        "topic": "AI Governance",
        "url": "https://apnews.com/article/un-draft-framework-geneva-ai-summit",
        "tags": ["AI Governance", "United Nations", "Pre-Summit", "Geneva Summit"],
        "entities": ["United Nations", "Geneva", "OECD", "AI Safety Accord"],
        "summary": "Associated Press covers the United Nations release of its preliminary AI evaluation draft one month ahead of the Geneva summit, outlining shared benchmark testing.",
        "content": (
            "NEW YORK — The United Nations Office for Digital Cooperation released a draft safety evaluation blueprint "
            "on October 14, laying the groundwork for the November Geneva AI Safety Summit. Working alongside OECD "
            "specialists, the draft proposed standardized pre-deployment testing for biosecurity, cyber resilience, and "
            "systemic bias. Member states were invited to submit amendments prior to the November plenary."
        ),
    },

    # --- Storyline 2: European Clean Energy Grid & Carbon Border Policy ---
    {
        "title": "EU Approves €45 Billion Cross-Border Clean Grid Modernization Package",
        "source": "DW News",
        "publish_date": "2026-11-24",
        "topic": "Climate & Energy",
        "url": "https://www.dw.com/en/eu-clean-grid-modernization-package-2026",
        "tags": ["Climate & Energy", "European Union", "Renewables", "Infrastructure"],
        "entities": ["European Union", "Brussels", "European Commission", "Clean Grid Package"],
        "summary": "DW News reports that EU energy ministers approved a €45 billion cross-border electricity grid expansion on November 24 to reduce renewable curtailment and stabilize power prices.",
        "content": (
            "BRUSSELS — European Union energy ministers approved a €45 billion grid modernization package on "
            "November 24, targeting high-voltage interconnectors between wind-rich northern corridors and industrial "
            "southern regions. The European Commission said the investment will cut wasted renewable generation by "
            "35 percent by 2032 and create an estimated 180,000 skilled jobs. Germany and Spain backed the funding "
            "formula, though several eastern member states requested additional transition grants for coal-dependent regions."
        ),
    },
    {
        "title": "Brussels backs €45bn power grid overhaul as industrial energy costs bite",
        "source": "Financial Times",
        "publish_date": "2026-11-25",
        "topic": "Climate & Energy",
        "url": "https://www.ft.com/content/eu-power-grid-overhaul-2026",
        "tags": ["Climate & Energy", "Industry", "European Union", "Energy Markets"],
        "entities": ["European Union", "Brussels", "European Commission", "Clean Grid Package"],
        "summary": "Financial Times emphasizes industrial competitiveness pressures behind the EU's €45 billion grid package and flags private utility concerns over permitting bottlenecks.",
        "content": (
            "European Union ministers signed off on a €45 billion cross-border electricity grid plan on November 24 "
            "in Brussels, aiming to lower wholesale electricity volatility for manufacturers. While the European Commission "
            "projected 180,000 new jobs, independent energy economists cited by the Financial Times estimated net job "
            "creation closer to 110,000 once legacy fossil-sector reductions are factored in. Senior utility executives "
            "speaking anonymously cautioned that national permitting delays could push project completion past 2034 "
            "unless fast-track land rules are enacted."
        ),
    },
    {
        "title": "Europe's €45bn clean grid deal wins climate praise, sparks debate over consumer bills",
        "source": "The Guardian",
        "publish_date": "2026-11-26",
        "topic": "Climate & Energy",
        "url": "https://www.theguardian.com/environment/2026/nov/26/eu-clean-grid-deal",
        "tags": ["Climate & Energy", "Consumers", "European Union", "Net Zero"],
        "entities": ["European Union", "Brussels", "European Commission", "Clean Grid Package"],
        "summary": "The Guardian highlights climate groups praising the November 24 EU grid investment while consumer advocates warn grid network tariffs could raise short-term household bills.",
        "content": (
            "Environmental organizations welcomed the European Union's €45 billion grid modernization package approved "
            "on November 24 as essential for integrating offshore wind and solar capacity. The European Commission confirmed "
            "the plan aims to cut renewable curtailment by 35 percent. However, household consumer groups warned that "
            "network transmission surcharges could add 4 to 6 percent to residential bills over the next three years "
            "before lower wholesale renewable prices take effect."
        ),
    },
    {
        "title": "EU grid operators warn of record renewable curtailment ahead of ministerial vote",
        "source": "Reuters",
        "publish_date": "2026-10-28",
        "topic": "Climate & Energy",
        "url": "https://www.reuters.com/sustainability/eu-grid-curtailment-warning-2026",
        "tags": ["Climate & Energy", "Grid Operators", "European Union", "Renewables"],
        "entities": ["European Union", "Brussels", "European Commission", "Clean Grid Package"],
        "summary": "Reuters reported in late October that European transmission operators warned of surging wind and solar curtailment, building urgency for the November grid funding vote.",
        "content": (
            "BRUSSELS — European electricity transmission operators warned on October 28 that congested regional power "
            "lines forced record curtailment of wind and solar output in 2026, costing consumers billions of euros. "
            "The technical assessment urged the European Commission and member states to prioritize cross-border "
            "interconnectors at the upcoming November ministerial council."
        ),
    },

    # --- Storyline 3: Education Reform & Private School Tax Policy ---
    {
        "title": "Education Ministries Review Private School Tax Exemptions Amid Public Funding Debate",
        "source": "NPR",
        "publish_date": "2026-11-28",
        "topic": "Education Policy",
        "url": "https://www.npr.org/2026/11/28/education-private-school-tax-review",
        "tags": ["Education Policy", "Public Schools", "Equity", "Tax Policy"],
        "entities": ["OECD", "Department of Education", "Public School Coalition"],
        "summary": "NPR examines growing policy debates across OECD nations over removing tax exemptions for private schools to fund public classroom resources and teacher pay.",
        "content": (
            "Education policymakers across several OECD countries are reassessing charitable tax exemptions for "
            "fee-charging private schools following a November 28 parliamentary policy brief. Supporters of reform, "
            "including the Public School Coalition, argue that ending tax breaks could generate $1.8 billion annually "
            "for underfunded public schools and reduce socioeconomic segregation. Private school associations countered "
            "that higher tuition fees could push up to 90,000 students into already crowded state classrooms, though "
            "independent fiscal analysts estimated the displacement figure closer to 35,000 students."
        ),
    },
    {
        "title": "Private school tax reform sparks fierce debate over parental choice and equity",
        "source": "The Guardian",
        "publish_date": "2026-11-29",
        "topic": "Education Policy",
        "url": "https://www.theguardian.com/education/2026/nov/29/private-school-tax-reform",
        "tags": ["Education Policy", "Inequality", "Private Schools", "Reform"],
        "entities": ["OECD", "Department of Education", "Public School Coalition"],
        "summary": "The Guardian focuses on widening academic resource gaps highlighted in the OECD education review and quotes teachers backing redirected public funding.",
        "content": (
            "A new OECD comparative review cited in the November 28 policy brief found that private schools spend "
            "substantially more per pupil on laboratories, tutoring, and extracurricular programs than nearby state "
            "schools. The Public School Coalition endorsed removing charitable tax status to raise an estimated "
            "$1.8 billion for state teacher recruitment. Meanwhile, parent advocacy groups argued that families who "
            "choose specialized independent schools for neurodivergent learners could face undue financial strain."
        ),
    },
    {
        "title": "Economists split on fiscal impact of ending private school tax breaks",
        "source": "Associated Press",
        "publish_date": "2026-11-30",
        "topic": "Education Policy",
        "url": "https://apnews.com/article/economists-private-school-tax-breaks-2026",
        "tags": ["Education Policy", "Economics", "Tax Policy", "Public Schools"],
        "entities": ["OECD", "Department of Education", "Public School Coalition"],
        "summary": "Associated Press reports that economists agree ending tax breaks would raise gross revenue, but disagree sharply on how many pupils would transfer to public schools.",
        "content": (
            "Following the November 28 parliamentary policy brief on private school taxation, economists expressed "
            "broad agreement that removing tax exemptions would raise significant gross revenue, while disagreeing "
            "on net budgetary gains. While reform advocates projected $1.8 billion in net funding for state schools, "
            "an unnamed treasury official suggested net gains might be closer to $1.1 billion if student transfers "
            "exceed initial forecasts. The Department of Education stated that a formal impact assessment will be "
            "published before any legislation is tabled."
        ),
    },
]

SAMPLE_TIMELINES = [
    {
        "event_name": "UN & OECD Publish Draft AI Safety Evaluation Blueprint",
        "date": "2026-10-14",
        "summary": "The United Nations Office for Digital Cooperation and OECD released preliminary standards for pre-deployment AI red-teaming ahead of the Geneva summit.",
        "topic": "AI Governance",
        "sources": ["Associated Press"],
    },
    {
        "event_name": "32 Nations Sign Geneva AI Safety Accord",
        "date": "2026-11-18",
        "summary": "Delegates from 32 nations signed the Geneva AI Safety Accord committing to shared pre-deployment safety audits and incident reporting within 12 months.",
        "topic": "AI Governance",
        "sources": ["Reuters", "BBC", "Al Jazeera", "CNBC"],
    },
    {
        "event_name": "Global South & Civil Society Raise Enforcement and Compute Concerns",
        "date": "2026-11-20",
        "summary": "Civil society monitors questioned the lack of binding penalties while African Union and Southeast Asian delegates pushed for shared compute funding.",
        "topic": "AI Governance",
        "sources": ["BBC", "Al Jazeera"],
    },
    {
        "event_name": "EU Grid Operators Warn of Record Renewable Curtailment",
        "date": "2026-10-28",
        "summary": "Transmission operators warned congested lines wasted record wind and solar power, urging cross-border grid investment.",
        "topic": "Climate & Energy",
        "sources": ["Reuters"],
    },
    {
        "event_name": "EU Ministers Approve €45B Clean Grid Modernization Package",
        "date": "2026-11-24",
        "summary": "EU energy ministers approved €45 billion for cross-border interconnectors aimed at cutting renewable curtailment by 35% by 2032.",
        "topic": "Climate & Energy",
        "sources": ["DW News", "Financial Times", "The Guardian"],
    },
]


def seed_database(reset: bool = False, db_path: str = None, include_samples: bool = False) -> None:
    """
    Initialize SQLite schema and default sources/topics.
    Attempts to fetch live newest headlines from active default RSS feeds on
    empty databases; only inserts static offline sample stories when
    `include_samples=True` or when offline with 0 live articles fetched.
    """
    target_path = db_path or config.DB_PATH
    if reset and os.path.exists(target_path):
        os.remove(target_path)

    init_schema(target_path)

    conn = get_connection(target_path)
    try:
        for src in config.DEFAULT_SOURCES:
            conn.execute(
                "INSERT OR IGNORE INTO Sources (name, url, active) VALUES (?, ?, ?)",
                (src["name"], src["url"], src["active"]),
            )
        art_count = conn.execute("SELECT COUNT(*) FROM Articles").fetchone()[0]
        conn.commit()
    finally:
        conn.close()

    # On a fresh database without explicit sample flag, pull live newest RSS headlines first
    if art_count == 0 and not include_samples and target_path == config.DB_PATH:
        try:
            from services.news_collector import collect_from_active_sources
            live_res = collect_from_active_sources(max_per_source=8)
            art_count = int(live_res.get("total_fetched", 0))
        except Exception:
            art_count = 0

    if include_samples or art_count == 0:
        for art in SAMPLE_ARTICLES:
            upsert_article(
                title=art["title"],
                content=art["content"],
                summary=art["summary"],
                source=art["source"],
                publish_date=art["publish_date"],
                topic=art["topic"],
                url=art["url"],
                tags=art["tags"],
                entities=art["entities"],
                db_path=target_path,
            )

    conn = get_connection(target_path)
    try:
        tl_count = conn.execute("SELECT COUNT(*) FROM Timelines").fetchone()[0]
    finally:
        conn.close()

    if tl_count == 0:
        for tl in SAMPLE_TIMELINES:
            save_timeline_event(
                event_name=tl["event_name"],
                date=tl["date"],
                summary=tl["summary"],
                topic=tl["topic"],
                sources=tl["sources"],
                db_path=target_path,
            )

    conn = get_connection(target_path)
    try:
        da_count = conn.execute("SELECT COUNT(*) FROM DebateAnalyses").fetchone()[0]
    finally:
        conn.close()

    if da_count == 0:
        sample_feedback = {
            "link_to_motion": {
                "stance": "Supports Motion (Proposition)",
                "alignment": "Direct",
                "summary": "Your argument connects directly to the motion's core subject (private schools) and frames a harm that motivates government intervention.",
                "missing_links": [
                    "You explain why private schools may widen resource gaps, but you have not yet linked why a full ban (rather than regulation or taxation) is the necessary mechanism."
                ],
            },
            "claim_quality": {
                "clarity": "Clear core claim.",
                "specificity": "Moderate — 'unfair educational outcomes' and 'better resources' could be defined more concretely.",
                "relevance": "High relevance to the equity dimension of the motion.",
                "coaching": [
                    "Define what specific educational outcomes (e.g., university admission rates, lifetime earnings, civic cohesion) are affected.",
                    "Clarify whether the harm stems from private funding itself or from peer-group segregation.",
                ],
            },
            "evidence_evaluation": {
                "status": "missing",
                "badge": "❌ Evidence missing",
                "summary": "No empirical data, case studies, or causal mechanisms are cited to substantiate the claim.",
                "coaching": [
                    "Your claim lacks evidence showing how resource disparities in private schools translate into measurable outcome gaps. Consider citing comparative education data or an empirical study.",
                ],
            },
            "logical_structure": {
                "issues": [
                    {
                        "type": "Logical Leap",
                        "explanation": "Jumping from 'wealthy families access better resources' to 'governments should ban private schools' skips intermediate steps (such as whether banning private schools would actually improve public school outcomes).",
                    }
                ],
                "coaching": [
                    "Test the counterfactual: if private schools are banned, consider whether wealthy families might still purchase private tutoring or cluster in expensive public school districts.",
                ],
            },
            "impact_analysis": {
                "harms_benefits_clear": False,
                "impact_chain_complete": False,
                "stakeholders_identified": ["Wealthy families"],
                "coaching": [
                    "Identify affected stakeholders beyond wealthy families (e.g., low-income students, public school teachers, taxpayers).",
                    "Trace the full impact chain: mechanism -> classroom-level change -> long-term societal harm.",
                ],
            },
            "scores": {
                "relevance": 8,
                "logic": 6,
                "evidence": 2,
                "impact": 5,
                "overall": 5.3,
            },
        }
        save_debate_analysis(
            motion="THBT governments should ban private schools",
            argument="Private schools create unfair educational outcomes because wealthy families can access better resources.",
            feedback=sample_feedback,
            score=5.3,
            db_path=target_path,
        )


def main() -> None:
    """CLI entry point for initializing or resetting the local SQLite database."""
    parser = argparse.ArgumentParser(description="Initialize Debate Intelligence Hub SQLite database.")
    parser.add_argument("--reset", action="store_true", help="Delete and rebuild the SQLite database from scratch.")
    parser.add_argument("--with-samples", action="store_true", help="Include offline sample storylines.")
    args = parser.parse_args()
    seed_database(reset=args.reset, include_samples=args.with_samples)
    print(f"Database initialized successfully at: {config.DB_PATH}")


if __name__ == "__main__":
    sys.exit(main())
