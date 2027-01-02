"""Puts together the picture on my profile: one sky, with my name in bricks, my last weeks of
contributions built on a floating island, me turning on another, and a line about what I pushed
to last. The workflow in .github/workflows/live.yml runs it a few times a day.

The bricks, the figure and the clouds were drawn in 3D beforehand (assets/parts); this only
arranges them. Only public repositories are asked for, so nothing private can end up in the
picture. Needs Pillow.
"""
import json
import math
import os
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageSequence

ROOT = Path(__file__).resolve().parent.parent
PARTS = ROOT / "assets" / "parts"
LOGIN = os.environ.get("GITHUB_REPOSITORY_OWNER", "jeremy341")
# left out of "lately on": this profile, and what I would rather not list there
HIDDEN = {LOGIN.lower(), "egg", "droplet-bench"}
QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        weeks { contributionDays { weekday contributionLevel contributionCount } }
      }
    }
    repositories(first: 100, privacy: PUBLIC, ownerAffiliations: OWNER, isFork: false,
                 orderBy: {field: PUSHED_AT, direction: DESC}) {
      nodes { name defaultBranchRef { target { ... on Commit { committedDate } } } }
    }
  }
}
"""
LEVELS = {"FIRST_QUARTILE": "q1", "SECOND_QUARTILE": "q2", "THIRD_QUARTILE": "q3", "FOURTH_QUARTILE": "q4"}
SKY, INK = "#bfe3f5", "#1b2a34"  # the sky over the town on my website
SIZE = (1600, 1130)
# which cloud, where, how big, and where in the loop its drifting starts
CLOUDS = ((2, 850, 30, 0.7, 0.0), (1, 1390, 150, 0.55, 0.5), (3, 560, 575, 0.5, 0.25), (2, 30, 960, 0.55, 0.7),
          (1, 1340, 1008, 0.5, 0.4))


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


def board(weeks):
    """The island with a brick a day: a column a week, Sunday at the back."""
    grid = json.loads((PARTS / "grid.json").read_text())
    weeks = weeks[-grid["weeks"]:]
    days = [(day["weekday"], column, day) for column, week in enumerate(weeks)
            for day in week["contributionDays"] if day["contributionCount"]]
    days.sort(key=lambda found: found[:2])  # from the back row forwards, so the near ones cover the far
    busiest = max((day["contributionCount"] for _, _, day in days), default=1)
    canvas = part("board")

    def place(name, column, row, layer):
        x, y = grid["at"][name]
        x += round(column * grid["week"][0] + row * grid["day"][0])
        y += round(column * grid["week"][1] + row * grid["day"][1])
        layer.alpha_composite(part(name), (x, y))

    def tall(day):
        return max(1, round(grid["plates"] * (day["contributionCount"] / busiest) ** 0.5))

    shade = Image.new("RGBA", canvas.size)
    for row, column, day in days:
        place(f"shadow-{tall(day)}", column, row, shade)
    # a shadow falls on the baseplate, never on the sky or the earth beyond its edge
    shade.putalpha(ImageChops.multiply(shade.getchannel("A"), part("board-top").getchannel("A")))
    canvas.alpha_composite(shade)
    for row, column, day in days:
        place(f"b-{LEVELS[day['contributionLevel']]}-{tall(day)}", column, row, canvas)
    return canvas.crop(canvas.getchannel("A").getbbox())


def caption(user):
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    shown = json.loads((PARTS / "grid.json").read_text())["weeks"]
    count = sum(day["contributionCount"] for week in weeks[-shown:] for day in week["contributionDays"])
    words = f"{count:,} contributions in the last six months"
    # by the newest commit on the main branch: a push to any other branch says little
    newest = sorted((repo for repo in user["repositories"]["nodes"]
                     if repo["defaultBranchRef"] and repo["name"].lower() not in HIDDEN),
                    key=lambda repo: repo["defaultBranchRef"]["target"]["committedDate"], reverse=True)
    if newest:
        words += f", lately on {newest[0]['name']}"
    return words


def draw(user):
    built = board(user["contributionsCollection"]["contributionCalendar"]["weeks"])
    header = part("header")
    clouds = []
    for number, x, y, size, start in CLOUDS:
        cloud = part(f"cloud-{number}")
        clouds.append((cloud.resize((round(cloud.width * size), round(cloud.height * size)), Image.LANCZOS), x, y, start))
    font = ImageFont.truetype(str(PARTS / "figtree.ttf"), 36)
    font.set_variation_by_axes([600])
    words = caption(user)
    corners = Image.new("L", SIZE)
    ImageDraw.Draw(corners).rounded_rectangle([0, 0, SIZE[0] - 1, SIZE[1] + 40], radius=28, fill=255)

    frames = []
    with Image.open(PARTS / "figure.webp") as figure:
        turns = [turned.convert("RGBA") for turned in ImageSequence.Iterator(figure)]
    for n, me in enumerate(turns):
        once = 2 * math.pi * n / len(turns)  # everything that moves comes round once a loop
        frame = Image.new("RGBA", SIZE, SKY)
        for cloud, x, y, start in clouds:
            frame.alpha_composite(cloud, (max(0, x + round(22 * math.sin(once + start * 2 * math.pi))), y))
        # the two islands float, one going up while the other comes down; the big one is set by
        # its underside, which stays put however tall the towers are
        left = (SIZE[0] - built.width) // 2
        frame.alpha_composite(built, (left, SIZE[1] - 84 - built.height + round(7 * math.sin(once + math.pi))))
        frame.alpha_composite(header, (0, 16))
        frame.alpha_composite(me, (SIZE[0] - me.width - 70, 36 + round(11 * math.sin(once))))
        ImageDraw.Draw(frame).text((SIZE[0] / 2, SIZE[1] - 30), words, font=font, fill=INK, anchor="ms")
        frame.putalpha(corners)
        frames.append(frame)
    return frames


if __name__ == "__main__":
    target = ROOT / "dist" / "live.webp"
    target.parent.mkdir(exist_ok=True)
    frames = draw(fetch())
    frames[0].save(target, save_all=True, append_images=frames[1:], duration=100, loop=0, quality=80, method=4)
    print(f"Wrote {target}: {len(frames)} frames, {target.stat().st_size} bytes")
