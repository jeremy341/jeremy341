"""Puts together the picture on my profile: one sky, with my name in bricks, me turning on a
floating island, a line about what I pushed to last, and a brick for each thing I link to. The workflow in
.github/workflows/live.yml runs it a few times a day.

The bricks, the figure and the clouds were drawn in 3D beforehand (assets/parts); this only
arranges them. Only public repositories are asked for, so nothing private can end up in the
picture. Needs Pillow.
"""
import json
import math
import os
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont, ImageSequence

ROOT = Path(__file__).resolve().parent.parent
PARTS = ROOT / "assets" / "parts"
LOGIN = os.environ.get("GITHUB_REPOSITORY_OWNER", "jeremy341")
# left out of "lately on": this profile, and what I would rather not list there
HIDDEN = {LOGIN.lower(), "egg", "droplet-bench"}
QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(first: 100, privacy: PUBLIC, ownerAffiliations: OWNER, isFork: false,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes { name defaultBranchRef { target { ... on Commit { committedDate } } } }
    }
  }
}
"""
SKY, INK = "#bfe3f5", "#1b2a34"  # the sky over the town on my website
SIZE = (1600, 896)  # no taller than what is in it
# which cloud, where, how big, and where in the loop its drifting starts
CLOUDS = ((2, 850, 30, 0.7, 0.0), (1, 1390, 150, 0.55, 0.5), (3, 840, 495, 0.5, 0.25))


def fetch():
    body = json.dumps({"query": QUERY, "variables": {"login": LOGIN}}).encode()
    request = Request("https://api.github.com/graphql", body,
                      {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": "profile-card"})
    with urlopen(request, timeout=30) as response:
        answer = json.load(response)
    if answer.get("errors"):
        raise SystemExit(answer["errors"])
    return answer["data"]["user"]


def part(name):
    return Image.open(PARTS / f"{name}.png").convert("RGBA")


def caption(user):
    # by the newest commit on the main branch: a push to any other branch says little
    newest = sorted((repo for repo in user["repositories"]["nodes"]
                     if repo["defaultBranchRef"] and repo["name"].lower() not in HIDDEN),
                    key=lambda repo: repo["defaultBranchRef"]["target"]["committedDate"], reverse=True)
    return f"Lately on {newest[0]['name']}." if newest else ""


def draw(user):
    header = part("header")
    links = part("links")
    clouds = []
    for number, x, y, size, start in CLOUDS:
        cloud = part(f"cloud-{number}")
        clouds.append((cloud.resize((round(cloud.width * size), round(cloud.height * size)), Image.LANCZOS), x, y, start))
    font = ImageFont.truetype(str(PARTS / "figtree.ttf"), 36)
    font.set_variation_by_axes([700])
    words = caption(user)
    corners = Image.new("L", SIZE)
    ImageDraw.Draw(corners).rounded_rectangle([0, 0, SIZE[0] - 1, SIZE[1] - 1], radius=28, fill=255)

    frames = []
    with Image.open(PARTS / "figure.webp") as figure:
        # a little smaller than drawn, to float in a sky no taller than the words need
        turns = [turned.convert("RGBA").resize((480, 560), Image.LANCZOS) for turned in ImageSequence.Iterator(figure)]
    for n, me in enumerate(turns):
        once = 2 * math.pi * n / len(turns)  # everything that moves comes round once a loop
        frame = Image.new("RGBA", SIZE, SKY)
        for cloud, x, y, start in clouds:
            frame.alpha_composite(cloud, (max(0, x + round(22 * math.sin(once + start * 2 * math.pi))), y))
        frame.alpha_composite(header.crop((0, 1, *header.size)), (0, 0))
        frame.alpha_composite(me, (SIZE[0] - me.width - 87, 20 + round(8 * math.sin(once))))
        # under what the header says about me, and starting where its words do
        ImageDraw.Draw(frame).text((88, 568), words, font=font, fill=INK, anchor="ls")
        frame.alpha_composite(links, (0, SIZE[1] - links.height))
        frame.putalpha(corners)
        frames.append(frame)
    return frames


if __name__ == "__main__":
    target = ROOT / "dist" / "live.webp"
    target.parent.mkdir(exist_ok=True)
    frames = draw(fetch())
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=100, loop=0, quality=80, method=4)
    print(f"Wrote {target}: {len(frames)} frames, {target.stat().st_size} bytes")
