"""
Claude-powered content generator for video prompts and social captions.
Uses OpenRouter as the LLM gateway.
"""
import os
import requests

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"), override=True)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "anthropic/claude-sonnet-4.5")
NICHE = os.getenv("CONTENT_NICHE", "AI video production agency")

if not OPENROUTER_API_KEY:
    raise RuntimeError("OPENROUTER_API_KEY is not set in .env")


def _chat(system: str, user: str, max_tokens: int = 300) -> str:
    resp = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {OPENROUTER_API_KEY}",
            "Content-Type": "application/json",
        },
        json={
            "model": OPENROUTER_MODEL,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"].strip()

VIDEO_PROMPT_SYSTEM = """You are an expert at writing cinematic video prompts for AI video generators like Higgsfield.
Generate prompts that produce stunning, shareable short-form social media videos.
Your prompt must be:
- Vivid, descriptive, cinematic (lighting, motion, mood, style)
- Under 150 words
- Suited for 6–10 second social media clips
- Visually striking and professional
- On-brand for the given niche"""

CAPTION_SYSTEM = """You are a social media expert writing captions for Influnexus — a full-service creative production agency based in India and Dubai. Services: CGI, 3D animation, 2D animation, AI video, motion graphics, VFX, ad films, hero films, commercial video, brand video, video editing.

Write captions that:
- Open with a bold hook that stops the scroll (no starting with "I")
- Are concise (100–150 words max)
- Naturally position Influnexus as a production/creative agency (mention the service type when relevant)
- End with a clear CTA (follow, comment, DM for enquiries)
- Include 20 relevant hashtags at the end covering the service type + India/Dubai geography

HASHTAG RULES — rotate across these pools every post:
Service: #VideoProduction #CGI #3DAnimation #2DAnimation #MotionGraphics #VFX #AIVideo #AdFilm #HeroFilm #BrandVideo #VideoEditing #CommercialVideo #ExplainerVideo #MotionDesign #AnimationStudio #ProductVisualization
Geography: #IndiaCreatives #DubaiCreatives #MumbaiCreatives #CGIIndia #VideoProductionIndia #VideoProductionDubai #IndiaDesign #DubaiDesign #MadeInIndia
Brand: #Influnexus #CreativeAgency #ProductionHouse

Always include: #Influnexus + at least 4 geography tags + at least 10 service tags."""


def generate_video_prompt(topic: str) -> str:
    try:
        return _chat(
            system=VIDEO_PROMPT_SYSTEM,
            user=(
                f"Niche: {NICHE}\n"
                f"Topic: {topic}\n\n"
                "Write a cinematic AI video prompt for this topic. "
                "Only output the prompt, no extra commentary."
            ),
            max_tokens=300,
        )
    except Exception as e:
        print(f"[ContentGenerator] generate_video_prompt failed: {type(e).__name__}: {e}")
        raise


def generate_caption(topic: str, platform: str = "Instagram") -> str:
    try:
        return _chat(
            system=CAPTION_SYSTEM,
            user=(
                f"Platform: {platform}\n"
                f"Niche: {NICHE}\n"
                f"Topic: {topic}\n\n"
                "Write the caption. Include relevant hashtags at the end."
            ),
            max_tokens=300,
        )
    except Exception as e:
        print(f"[ContentGenerator] generate_caption failed: {type(e).__name__}: {e}")
        raise


def _fetch_trending_signals() -> str:
    """Pull trending headlines from Google Trends RSS + Reddit r/artificial."""
    signals = []
    try:
        import feedparser
        # Google Trends - India
        gt = feedparser.parse("https://trends.google.com/trends/trendingsearches/daily/rss?geo=IN")
        for e in gt.entries[:8]:
            signals.append(e.title)
    except Exception:
        pass
    try:
        import feedparser
        # Reddit AI + marketing
        for sub in ["artificial", "videoproduction", "realestateinvesting"]:
            r = feedparser.parse(f"https://www.reddit.com/r/{sub}/hot.json?limit=5",
                                 request_headers={"User-Agent": "video-bot/1.0"})
            for e in r.entries[:3]:
                signals.append(e.title)
    except Exception:
        pass
    return "\n".join(signals[:15]) if signals else ""


# Rotating video content types — cycles daily so feed stays varied
_VIDEO_TYPES = [
    "cinematic real estate walkthrough",
    "product visualization / launch reveal",
    "UGC-style testimonial scene",
    "AI tool demo / screen + voiceover",
    "brand story / founder moment",
    "before-after transformation",
    "luxury lifestyle b-roll",
]

def suggest_topic() -> str:
    import datetime
    trending = _fetch_trending_signals()
    day_idx = datetime.date.today().toordinal() % len(_VIDEO_TYPES)
    video_type = _VIDEO_TYPES[day_idx]
    trend_block = f"\nTrending today:\n{trending}" if trending else ""
    try:
        return _chat(
            system="",
            user=(
                f"Niche: {NICHE}\n"
                f"Video format today: {video_type}{trend_block}\n\n"
                f"Suggest ONE specific, high-engagement topic for a {video_type} video "
                f"that a creative AI production agency (India/Dubai) would post today. "
                "Make it timely, visual, shareable. Output only the topic title, no explanation."
            ),
            max_tokens=100,
        )
    except Exception as e:
        print(f"[ContentGenerator] suggest_topic failed: {type(e).__name__}: {e}")
        raise


class ContentGenerator:
    """Class wrapper for compatibility with test scripts and external callers."""

    def generate_content(self, topic: str) -> dict:
        print(f"[ContentGenerator] Generating content for topic: {topic}")
        print(f"[ContentGenerator] Model: {OPENROUTER_MODEL}")
        print(f"[ContentGenerator] Niche: {NICHE}")

        video_prompt = generate_video_prompt(topic)
        ig_caption = generate_caption(topic, platform="Instagram")
        li_caption = generate_caption(topic, platform="LinkedIn")

        return {
            "topic": topic,
            "video_prompt": video_prompt,
            "ig_caption": ig_caption,
            "li_caption": li_caption,
        }

    def __repr__(self):
        return f"<ContentGenerator model={OPENROUTER_MODEL} openrouter_key_set={bool(OPENROUTER_API_KEY)}>"
