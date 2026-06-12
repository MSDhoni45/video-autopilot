"""
Prompt library — preset cinematic prompt templates organized by category.
Users pick a category in Telegram, then a specific template, then customize it.
"""

TEMPLATES = {
    "luxury": {
        "label": "💎 Luxury & Lifestyle",
        "prompts": [
            "A sleek black luxury sports car drifts through a rain-soaked neon Tokyo street at midnight, reflections shimmering on wet asphalt, cinematic anamorphic lens flare, slow-motion camera tracking from low angle, moody cyberpunk color grading, atmospheric fog",
            "A close-up macro shot of a luxury watch on a marble surface, golden hour sunlight catching the dial, slow rotating camera orbit, soft bokeh background, premium product photography aesthetic, warm cinematic tones",
            "Champagne being poured into a crystal glass in slow motion, golden bubbles cascading, dark moody background with rim lighting, ultra-detailed macro shot, luxury commercial style",
            "A penthouse infinity pool overlooking a city skyline at sunset, drone camera slowly lifting up to reveal the panoramic view, golden hour lighting, cinematic color grade",
        ],
    },
    "real_estate": {
        "label": "🏠 Real Estate",
        "prompts": [
            "Cinematic drone shot flying over a modern luxury villa with infinity pool, palm trees swaying, golden hour lighting, smooth aerial movement revealing the property, professional real estate showcase",
            "A sleek modern living room interior, soft natural light streaming through floor-to-ceiling windows, slow dolly camera push-in, minimalist furniture, neutral color palette, architectural digest aesthetic",
            "Walkthrough of a stunning modern kitchen with marble countertops and pendant lights, smooth gimbal movement, warm interior lighting, premium real estate marketing style",
            "Aerial drone reveal of a beachfront mansion at sunset, palm trees, white sand, turquoise water, slow cinematic pull-back, vibrant tropical colors",
        ],
    },
    "product": {
        "label": "📦 Product Reveals",
        "prompts": [
            "A sleek smartphone floating and rotating slowly on a dark gradient background, dramatic studio lighting, lens flare highlights, premium tech commercial style, ultra-sharp details",
            "A pair of premium sneakers spinning on a pedestal, dramatic colored gel lighting (purple and cyan), slow-motion dust particles in the air, hype product reveal aesthetic",
            "A luxury skincare bottle on a marble surface with water droplets, soft natural lighting, slow camera orbit, clean minimalist commercial style, fresh and premium feel",
            "A pair of wireless earbuds emerging from their charging case, magnetic floating animation, sleek tech product showcase, cool blue accent lighting, hyper-detailed",
        ],
    },
    "people": {
        "label": "👤 People & Lifestyle",
        "prompts": [
            "A young entrepreneur in a sharp suit walking confidently through a modern glass office, slow-motion tracking shot from the side, cinematic lighting, motivational vibe, golden hour through windows",
            "A fitness model doing pull-ups in a sunlit industrial gym, dramatic side lighting, slow-motion sweat droplets, gritty intense atmosphere, cinematic color grade",
            "A barista crafting latte art in a stylish minimalist café, close-up of the pour, warm morning light, soft bokeh, slow-motion liquid flow, lifestyle commercial aesthetic",
            "A couple walking hand-in-hand along a beach at sunset, silhouetted against the glowing horizon, slow tracking shot, romantic golden hour lighting, cinematic anamorphic style",
        ],
    },
    "nature": {
        "label": "🌅 Nature & Travel",
        "prompts": [
            "A breathtaking drone shot soaring over snow-capped mountain peaks at sunrise, golden light hitting the summits, smooth cinematic aerial movement, epic adventure travel vibe",
            "A timelapse of clouds rolling over a tropical island lagoon, turquoise water, palm trees, vibrant tropical colors, peaceful and inspiring mood",
            "Northern lights dancing over a snowy forest, slow camera pan upward to reveal the aurora, deep blues and greens, magical atmospheric scene",
            "A waterfall cascading down a moss-covered cliff in a rainforest, slow-motion water droplets, lush green foliage, mystical morning fog, cinematic nature documentary style",
        ],
    },
    "food": {
        "label": "🍔 Food & Beverage",
        "prompts": [
            "A juicy burger being assembled in slow-motion, sesame bun, melted cheese stretching, fresh lettuce and tomato falling into place, dramatic side lighting, mouth-watering food commercial style",
            "Hot coffee being poured into a ceramic cup with steam rising, slow-motion close-up, warm morning light, cozy café atmosphere, rich brown tones",
            "A pizza being pulled apart with melted cheese stretching dramatically, oven-warm lighting, rustic wooden background, hyper-detailed food cinematography",
            "Fresh sushi being plated by a chef in a high-end Japanese restaurant, precise hands, soft pendant lighting, minimalist plating, premium food commercial style",
        ],
    },
    "tech": {
        "label": "💻 Tech & AI",
        "prompts": [
            "A futuristic AI interface with holographic data visualizations floating in mid-air, neon blue and purple glow, sleek sci-fi aesthetic, slow camera push-in, cyberpunk vibe",
            "A robotic arm assembling a piece of advanced tech in a clean white lab, precise mechanical movements, soft studio lighting, minimalist futuristic style",
            "A developer's hands typing on a backlit mechanical keyboard, multiple monitors glowing with code, dark moody atmosphere, RGB accent lighting, hacker aesthetic",
            "A glowing neural network animation with nodes connecting and pulsing, abstract data visualization, deep space background, sci-fi tech commercial style",
        ],
    },
    "fitness": {
        "label": "💪 Fitness & Sports",
        "prompts": [
            "An athlete sprinting on a track at sunset, slow-motion side tracking shot, dramatic lens flare, sweat droplets, cinematic motivational sports commercial",
            "A boxer training in a gritty old-school gym, hitting a heavy bag, dust particles in shafts of light, black-and-white moody aesthetic, intense atmosphere",
            "A surfer riding a massive wave at golden hour, drone tracking shot, spray and ocean mist, vibrant blues and oranges, epic action sports cinematography",
            "A yoga practitioner doing poses on a cliff overlooking the ocean at sunrise, peaceful slow camera orbit, warm golden light, serene mindful atmosphere",
        ],
    },
}


def list_categories() -> list[tuple[str, str]]:
    """Return list of (key, label) for all categories."""
    return [(key, data["label"]) for key, data in TEMPLATES.items()]


def get_prompts(category_key: str) -> list[str]:
    """Return all prompts in a category."""
    return TEMPLATES.get(category_key, {}).get("prompts", [])


def get_prompt(category_key: str, index: int) -> str:
    """Get a specific prompt by category and index."""
    prompts = get_prompts(category_key)
    if 0 <= index < len(prompts):
        return prompts[index]
    return ""
