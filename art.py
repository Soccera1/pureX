"""Original scalable shell icons and desktop backgrounds."""
from functools import lru_cache
from gi.repository import GdkPixbuf

DEFS = """
<defs>
 <linearGradient id="metal" x2="0" y2="1">
  <stop stop-color="#fff"/><stop offset=".47" stop-color="#bcc5ce"/>
  <stop offset=".55" stop-color="#89939f"/><stop offset="1" stop-color="#edf3f7"/>
 </linearGradient>
 <linearGradient id="blue" x2="0" y2="1">
  <stop stop-color="#c7efff"/><stop offset=".1" stop-color="#87d5ff"/>
  <stop offset="1" stop-color="#2b87da"/>
 </linearGradient>
 <radialGradient id="gel" cx=".5" cy=".8" r=".8">
  <stop stop-color="#94fbff"/><stop offset=".5" stop-color="#008ffc"/><stop offset="1" stop-color="#003796"/>
 </radialGradient>
 <linearGradient id="glass" x2="0" y2="1">
  <stop stop-color="white" stop-opacity=".94"/><stop offset="1" stop-color="white" stop-opacity=".07"/>
 </linearGradient>
 <linearGradient id="screen" x2="0" y2="1">
  <stop stop-color="#435366"/><stop offset="1" stop-color="#050914"/>
 </linearGradient>
 <linearGradient id="ivory" x2=".3" y2="1">
  <stop stop-color="white"/><stop offset=".55" stop-color="#e0e4e7"/><stop offset="1" stop-color="#8796a6"/>
 </linearGradient>
 <linearGradient id="aqua" x2=".18" y2="1">
  <stop stop-color="#efffff"/><stop offset=".18" stop-color="#99dafe"/>
  <stop offset=".8" stop-color="#4b96de"/><stop offset="1" stop-color="#2070bd"/>
 </linearGradient>
 <radialGradient id="shadow">
  <stop stop-color="#061524" stop-opacity=".48"/><stop offset="1" stop-color="#071c36" stop-opacity="0"/>
 </radialGradient>
</defs>"""

FOLDER = """
<ellipse fill="url(#shadow)" cx="32" cy="56" rx="32" ry="5"/>
<path fill="url(#blue)" stroke="#356a9b" d="M5 54L2 13Q2 10 5 10L23 8Q25 8 27 12L29 14L56 13Q59 13 59 17L58 52Z"/>
<path fill="#2962a1" d="M5 53L4 18L57 15L57 51Z"/>
<path fill="#e5f6ff" d="M7 50L6 19L55 17V49Z"/>
<path fill="url(#aqua)" stroke="#366c9c" d="M6 23L60 21Q63 21 62 25L58 52Q58 55 55 55L9 56Q6 56 6 53L4 26Q4 23 6 23Z"/>
<path fill="none" stroke="#e9ffff" d="M6 25L60 23M8 26L10 53"/>
<path fill="url(#glass)" opacity=".42" d="M6 26L60 24L57 42Q34 29 8 43Z"/>
<path stroke="#96ceff" d="M10 54L55 53"/>"""

ICONS = {
    "warning": """
    <ellipse fill="url(#shadow)" cx="32" cy="57" rx="32" ry="6"/>
    <path fill="#a96300" stroke="#804800" d="M28 7Q32 0 36 7L62 52Q65 58 58 58H6Q-1 58 2 52Z"/>
    <path fill="#ffbf0a" stroke="#ffe98a" stroke-width="2" d="M30 8Q32 4 34 8L59 52Q61 55 57 55H7Q3 55 5 52Z"/>
    <path fill="url(#glass)" d="M30 9Q32 6 34 9L48 33Q32 27 16 33Z"/>
    <path fill="#382206" d="M28 21Q32 18 36 21L34 39H30Z"/>
    <circle cx="32" cy="46" r="3.6" fill="#382206"/>""",
    "folder": FOLDER,
    "desktop": """
    <ellipse fill="url(#shadow)" cx="32" cy="58" rx="30" ry="5"/>
    <path d="M18 48H46L53 57H11Z" fill="url(#metal)" stroke="#60778e"/>
    <rect x="4" y="5" width="56" height="45" rx="7" fill="url(#ivory)" stroke="#546479"/>
    <rect x="9" y="10" width="46" height="33" rx="3" fill="url(#gel)" stroke="#11355d"/>
    <path fill="#88d2ff" d="M10 31Q25 5 54 32V42H10Z"/>
    <path fill="url(#glass)" d="M10 11H54V30Q29 16 10 30Z"/>
    <circle cx="51" cy="46" r="1.8" fill="#068bd8"/>""",
    "documents": FOLDER + """
    <g transform="rotate(-9 33 38)"><path fill="white" stroke="#4a79aa" d="M22 21H39L45 27V52H22Z"/>
    <path stroke="#829db2" d="M26 30H41M26 34H41M26 38H41M26 42H41M26 46H37"/></g>""",
    "network": """
    <ellipse fill="url(#shadow)" cx="32" cy="58" rx="30" ry="5"/>
    <circle cx="32" cy="30" r="27" fill="url(#gel)" stroke="#165487"/>
    <g stroke="#c7f8ff" fill="none" stroke-width="1.6">
     <ellipse cx="32" cy="30" rx="14" ry="26"/><ellipse cx="32" cy="30" rx="26" ry="12"/>
     <path d="M32 4V57M5 30H59M12 13Q32 24 52 13M12 47Q32 36 52 47"/>
    </g><ellipse fill="url(#glass)" cx="31" cy="18" rx="20" ry="12"/>""",
    "speaker": """
    <path fill="#161d24" d="M2 24H15L31 10V54L15 40H2Z"/>
    <path stroke="#151d24" fill="none" stroke-linecap="round" stroke-width="4.5"
     d="M38 24Q45 32 38 40M44 17Q58 32 44 47M51 10Q70 32 51 54"/>""",
    "wifi": """
    <path fill="none" stroke="#171c21" stroke-width="6" d="M3 18Q32 -4 61 18M10 28Q32 13 54 28M18 38Q32 28 46 38M25 48Q32 42 39 48"/>
    <circle cx="32" cy="55" r="4" fill="#171c21"/>""",
    "search": """
    <path stroke="#17202b" stroke-width="10" stroke-linecap="round" d="M42 42L57 57"/>
    <circle cx="25" cy="25" r="19" stroke="#17202b" stroke-width="6" fill="none"/>""",
    "sherlock": """
    <ellipse fill="url(#shadow)" cx="33" cy="57" rx="31" ry="5"/>
    <path stroke="#2a201b" stroke-width="12" stroke-linecap="round" d="M36 36L55 55"/>
    <path stroke="#c2854e" stroke-width="6" stroke-linecap="round" d="M36 34L56 54"/>
    <circle cx="24" cy="24" r="23" fill="url(#metal)" stroke="#414b55"/>
    <circle cx="24" cy="24" r="18.5" fill="url(#blue)" stroke="#3c667a"/>
    <path fill="#fff" opacity=".6" d="M8 28Q17 17 41 15A18 18 0 0 0 8 28"/>
    <ellipse cx="23" cy="15" rx="12" ry="6" fill="url(#glass)"/>""",
    "mail": """
    <ellipse fill="url(#shadow)" cx="32" cy="56" rx="31" ry="5"/>
    <g transform="rotate(-10 32 32)"><rect x="5" y="12" width="54" height="40" fill="url(#ivory)" stroke="#546d84"/>
    <path d="M5 52L32 25L59 52M6 13L32 38L58 13" fill="white" stroke="#6984a1"/>
    <rect x="38" y="8" width="20" height="25" fill="url(#gel)" stroke="white" stroke-width="3" stroke-dasharray="2 1"/>
    <path fill="white" d="M39 29L47 17L51 25L54 20L57 30Z"/></g>""",
    "keys": """
    <g transform="rotate(-12 32 32)">
    <rect x="2" y="14" width="60" height="36" rx="4" fill="url(#metal)" stroke="#526170"/>
    <path stroke="#fff" stroke-width="5" stroke-dasharray="6 2" d="M7 21H57M7 28H57M7 35H57"/>
    <rect x="16" y="40" width="32" height="5" fill="#fff"/></g>""",
    "energy": """
    <path fill="url(#metal)" stroke="#5d6269" d="M23 39H41V54L36 60H28L23 54Z"/>
    <path stroke="#484e56" stroke-width="2" d="M23 48H41M23 52H41M26 56H38"/>
    <path fill="#ffcd26" stroke="#b78222" d="M23 44C23 34 12 33 12 21A20 19 0 0 1 52 21C52 33 41 34 41 44Z"/>
    <path stroke="#9a651d" fill="none" stroke-width="2" d="M29 43L25 23L32 29L39 23L35 43"/>
    <ellipse fill="url(#glass)" cx="31" cy="14" rx="14" ry="9"/>""",
    "apps": FOLDER + """
    <g stroke="#216aa5" stroke-width="5"><path d="M16 41H48M20 50L35 25M31 27L45 50"/></g>
    <path stroke="white" stroke-width="3" d="M16 40H48M20 49L35 24M31 26L45 49"/>""",
    "finder": """
    <rect x="5" y="5" width="54" height="54" rx="5" fill="url(#blue)" stroke="#093d7a"/>
    <path fill="#ecf9ff" d="M39 6H54Q58 6 58 10V54Q58 58 54 58H35L33 36H26Z"/>
    <path fill="none" stroke="#103465" stroke-width="2.6" stroke-linecap="round"
     d="M39 6Q29 21 26 36H34Q32 45 36 59M18 18V25M46 18V25M13 39Q31 55 51 38"/>
    <path fill="url(#glass)" d="M6 11Q6 6 11 6H54Q58 6 58 11V23Q32 11 6 26Z"/>""",
    "disk": """
    <path fill="#687684" stroke="#263443" d="M4 43L12 9H52L60 43V55H4Z"/>
    <path fill="url(#metal)" stroke="#536272" d="M4 44L12 7H52L60 44Z"/>
    <path fill="#eaeef1" stroke="#7d8895" d="M10 39L16 11H48L54 39Z"/>
    <ellipse cx="32" cy="24" rx="15" ry="11" fill="url(#metal)" stroke="#768391"/>
    <ellipse cx="32" cy="24" rx="4" ry="3" fill="#667482"/>
    <path stroke="#333" stroke-width="3" d="M9 49H40"/>
    <circle cx="53" cy="49" r="2" fill="#aaff37"/>""",
    "home": """
    <path fill="#cdb393" stroke="#703e1b" d="M9 28L33 9L54 28V55H9Z"/>
    <path fill="#fff1cd" d="M10 28L32 10L44 28V55H10Z"/>
    <path fill="#94311a" d="M1 31L25 5H39L63 31H44L24 12L7 31Z"/>
    <path fill="#ee6637" d="M25 5H39L63 31H47Z"/>
    <path fill="#886049" d="M16 55V35H28V55Z"/>
    <path fill="url(#gel)" stroke="#fff" d="M32 34H42V45H32Z"/>
    <circle cx="25" cy="46" r="1.4" fill="#ffe774"/>""",
    "terminal": """
    <rect x="2" y="6" width="60" height="51" rx="5" fill="url(#metal)" stroke="#485565"/>
    <rect x="5" y="9" width="54" height="44" rx="3" fill="url(#screen)"/>
    <path stroke="#fff" stroke-width="3" fill="none" d="M11 18L20 25L11 32M24 33H38"/>
    <path fill="url(#glass)" opacity=".45" d="M6 10H58V22L6 42Z"/>""",
    "web": """
    <circle cx="32" cy="33" r="29" fill="url(#metal)" stroke="#465974"/>
    <circle cx="32" cy="33" r="25" fill="url(#gel)" stroke="#053a6e"/>
    <circle cx="32" cy="33" r="21" stroke="white" stroke-width="4" stroke-dasharray="1 3" fill="none"/>
    <path fill="#fff" d="M13 54L27 29L37 37Z"/><path fill="#ff352a" d="M51 11L27 29L37 37Z"/>
    <ellipse cx="32" cy="21" rx="19" ry="11" fill="url(#glass)"/>""",
    "file": """
    <path fill="#fff" stroke="#8994a5" d="M10 3H42L54 15V60H10Z"/>
    <path fill="url(#metal)" d="M42 3V15H54Z"/>
    <path stroke="#8aa6c9" stroke-width="2" d="M16 21H48M16 28H48M16 35H48M16 42H48M16 49H40"/>""",
    "trash": """
    <path fill="url(#metal)" stroke="#566471" d="M9 12H55L49 56Q32 64 15 56Z"/>
    <path fill="none" stroke="#647382" stroke-width="2" d="M15 17L20 55M23 17L26 58M32 17V59M41 17L38 58M49 17L44 55"/>
    <ellipse cx="32" cy="12" rx="24" ry="8" fill="url(#screen)" stroke="#eef5ff" stroke-width="3"/>""",
    "displays": """
    <rect x="4" y="7" width="56" height="39" rx="4" fill="url(#screen)" stroke="#192633" stroke-width="5"/>
    <path d="M12 14H51L12 31Z" fill="#fff" opacity=".42"/>
    <path d="M27 47H37L39 54H49V59H15V54H25Z" fill="#192633"/>""",
    "prefs": """
    <ellipse fill="url(#shadow)" cx="32" cy="57" rx="32" ry="5"/>
    <rect x="2" y="5" width="60" height="51" rx="5" fill="url(#ivory)" stroke="#495568"/>
    <rect x="6" y="9" width="52" height="43" rx="3" fill="url(#screen)" stroke="#a7b0b8"/>
    <g fill="url(#metal)" stroke="#303b47" stroke-width="2">
      <circle cx="26" cy="31" r="18"/><circle cx="45" cy="20" r="10"/><circle cx="45" cy="41" r="10"/>
    </g>
    <g stroke="#36414e" fill="none" stroke-width="5" stroke-dasharray="3 3">
      <circle cx="26" cy="31" r="14"/><circle cx="45" cy="20" r="8"/><circle cx="45" cy="41" r="8"/>
    </g>
    <circle cx="26" cy="31" r="8" fill="url(#gel)" stroke="#233e5c"/>
    <circle cx="45" cy="20" r="3" fill="#535b60"/><circle cx="45" cy="41" r="3" fill="#535b60"/>
    <rect x="6" y="9" width="52" height="18" rx="3" fill="url(#glass)" opacity=".65"/>""",
    "logo": """
    <path fill="url(#gel)" stroke="#104d9c" stroke-width="2" d="M32 2C27 15 9 30 9 41A23 21 0 0 0 55 41C55 29 37 14 32 2Z"/>
    <ellipse cx="30" cy="31" rx="13" ry="9" fill="url(#glass)"/>""",
}
ICONS["edit"] = ICONS["file"] + """
<g transform="rotate(32 43 31)"><rect x="39" y="2" width="9" height="49" fill="#ffbf21" stroke="#995d07"/>
<path fill="#36302b" d="M39 51L44 62L48 51Z"/><path stroke="#fff4ab" stroke-width="2" d="M42 6V50"/></g>"""


def badge(background, symbol, color="white"):
    return f"""
    <ellipse cx="32" cy="58" rx="30" ry="5" fill="url(#shadow)"/>
    <rect x="5" y="4" rx="11" width="54" height="54" fill="{background}" stroke="#44596e"/>
    <rect x="7" y="6" rx="9" width="50" height="27" fill="url(#glass)"/>
    <text x="32" y="44" text-anchor="middle" font-family="DejaVu Sans" font-size="35"
          font-weight="bold" fill="{color}">{symbol}</text>"""


DISC = """
    <circle cx="31" cy="32" r="28" fill="url(#ivory)" stroke="#697988"/>
    <path fill="#94dbf5" d="M6 21L31 32L11 12Z"/>
    <path fill="#ffd0d5" d="M12 12L31 32L21 7Z"/>
    <path fill="#fffac2" d="M50 52L31 32L43 56Z"/>
    <path fill="#95ead2" d="M56 42L31 32L50 52Z"/>
    <circle cx="31" cy="32" r="25" fill="none" stroke="white"/>
    <circle cx="31" cy="32" r="10" fill="url(#metal)" stroke="#8494a5"/>
    <circle cx="31" cy="32" r="5" fill="#304051" stroke="white"/>"""

ICONS.update({
    "previous": """
    <path fill="url(#gel)" stroke="#084483" d="M3 32L32 5V19H59V45H32V59Z"/>
    <path fill="url(#glass)" d="M7 31L30 10V21H57V31Z"/>""",
    "stop": """
    <circle cx="32" cy="32" r="28" fill="#db2722" stroke="#93322a" stroke-width="2"/>
    <path stroke="white" stroke-linecap="round" stroke-width="8" d="M20 20L44 44M44 20L20 44"/>
    <ellipse fill="url(#glass)" cx="32" cy="20" rx="21" ry="14"/>""",
    "reload": """
    <path d="M54 34A22 22 0 1 1 44 14" stroke="#138040" stroke-width="12" fill="none"/>
    <path d="M55 1V29H27Z" fill="#148340"/>
    <path d="M12 25Q20 5 43 13" fill="none" stroke="#70d695" stroke-width="4"/>""",
    "star": """
    <path fill="#ffbc19" stroke="#9b6a15" stroke-width="2" d="M32 3L41 22L62 25L47 39L51 60L32 50L13 60L17 39L2 25L23 22Z"/>
    <path fill="url(#glass)" d="M32 6L40 24L59 26L32 38L6 26L24 24Z"/>""",
    "printer": """
    <path fill="white" stroke="#657181" d="M14 2H50V30H14Z"/>
    <rect x="2" y="18" width="60" height="30" rx="6" fill="url(#metal)" stroke="#485360"/>
    <path fill="white" stroke="#657181" d="M14 35H50V61H14Z"/>
    <path stroke="#55749c" stroke-width="3" d="M20 41H44M20 48H44M20 55H38"/>
    <circle cx="53" cy="25" r="3" fill="#3f8"/>""",
    "camera": """
    <rect x="3" y="14" width="58" height="39" rx="6" fill="url(#metal)" stroke="#475468"/>
    <path fill="#3e4b58" d="M10 14V10H19V14M28 14L31 8H45L49 14"/>
    <circle cx="36" cy="34" r="17" fill="url(#screen)" stroke="#fff"/>
    <circle cx="36" cy="34" r="11" fill="url(#gel)"/>
    <ellipse cx="34" cy="30" rx="8" ry="5" fill="url(#glass)"/>
    <rect x="7" y="19" width="11" height="7" fill="#fff"/>""",
    "calculator": """
    <rect x="11" y="2" width="42" height="59" rx="6" fill="url(#ivory)" stroke="#515867"/>
    <rect x="15" y="7" width="34" height="13" rx="2" fill="#bbc595" stroke="#606e55"/>
    <text x="46" y="17" text-anchor="end" font-size="10" font-family="monospace">123.4</text>"""
    + "".join(f'<rect x="{15+9*x}" y="{24+9*y}" width="7" height="7" rx="2" '
              f'fill="url(#{ "gel" if x == 3 else "screen" })"/>' for x in range(4) for y in range(4)),
    "clock": """
    <circle cx="32" cy="32" r="29" fill="url(#metal)" stroke="#47586a"/>
    <circle cx="32" cy="32" r="25" fill="white" stroke="#72849b"/>
    <circle cx="32" cy="32" r="21" stroke="#243347" stroke-width="5" stroke-dasharray="2 9" fill="none"/>
    <path d="M20 24L32 32L44 19" fill="none" stroke="#171c25" stroke-width="3" stroke-linecap="round"/>
    <path d="M32 32L25 51" stroke="red" stroke-width="1.5"/>
    <circle cx="32" cy="32" r="3" fill="url(#gel)"/>""",
    "note": """
    <path fill="#ed9e41" d="M1 15L50 4L62 50L12 61Z"/>
    <path fill="#ffed74" stroke="#c6a545" d="M10 4L61 10L56 47L41 60L4 54Z"/>
    <path fill="#fff9cc" d="M41 60L44 45L56 47Z"/>
    <path stroke="#93743c" d="M16 19L50 23M15 27L49 31M14 35L40 38"/>""",
    "chess": badge("#7a4932", "♞"),
    "pdf": ICONS["file"] + """
    <rect x="3" y="25" width="48" height="22" rx="4" fill="#ba3228"/>
    <text x="9" y="42" font-size="17" font-weight="bold" fill="white">PDF</text>""",
    "movie": """
    <path d="M3 9H61V55H3Z" fill="url(#screen)" stroke="#31353b"/>
    <path d="M5 13H60M5 51H60" stroke="#eef5ff" stroke-width="4" stroke-dasharray="5 3"/>
    <rect x="8" y="18" width="48" height="28" fill="url(#gel)"/>
    <path d="M25 22L43 32L25 42Z" fill="white"/>""",
    "music": DISC + """
    <path fill="#7543ac" stroke="#56208b" d="M28 14L56 6V46H50V17L34 22V51H28Z"/>
    <g fill="#8145bc" stroke="#56208b">
    <ellipse cx="24" cy="51" rx="10" ry="7"/><ellipse cx="46" cy="45" rx="10" ry="7"/></g>
    <path stroke="#e9caff" stroke-width="2" d="M18 49L25 47M40 43L47 41M30 16L53 10"/>""",
    "book": """
    <rect x="7" y="5" width="49" height="56" rx="6" fill="#703f23"/>
    <rect x="8" y="6" width="46" height="51" rx="4" fill="white"/>
    <rect x="7" y="3" width="48" height="50" rx="5" fill="#b26e38" stroke="#84491c"/>
    <path stroke="#72451e" stroke-width="2" d="M14 4V52"/>
    <text x="17" y="39" fill="#ffeab0" font-size="30">@</text>
    <path stroke="#50bcfb" stroke-width="6" d="M53 14H60M53 24H60M53 34H60"/>""",
    "disc": DISC,
    "monitor": badge("#183131", "∿", "#42f96a"), "color": badge("#be3d98", "◒"),
})


ICONS["next"] = '<g transform="translate(64 0) scale(-1 1)">' + ICONS["previous"] + '</g>'
ICONS["quicktime"] = """
    <circle cx="30" cy="30" r="27" fill="url(#gel)" stroke="#184975"/>
    <circle cx="30" cy="30" r="17" fill="white" stroke="#22639a"/>
    <path d="M23 18V42L43 30Z" fill="url(#screen)"/>
    <path d="M34 43L51 60H63L45 40Z" fill="#0071c7"/>
    <ellipse fill="url(#glass)" cx="30" cy="18" rx="20" ry="13"/>"""


def render(body, width, height, view="0 0 64 64"):
    loader = GdkPixbuf.PixbufLoader.new_with_type("svg")
    loader.write(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="{view}" preserveAspectRatio="none">{DEFS}{body}</svg>'.encode())
    loader.close()
    return loader.get_pixbuf()


ICONS["picture"] = """
    <rect x="6" y="6" width="52" height="52" rx="1" fill="white" stroke="#8595a8"/>
    <rect x="10" y="10" width="44" height="37" fill="url(#gel)"/>
    <circle cx="23" cy="20" r="6" fill="#fff7ae"/>
    <path fill="#6679a1" d="M10 44L34 18L54 44V47H10Z"/>
    <path fill="white" d="M24 29L34 18L44 31L34 26L30 30Z"/>
    <path fill="#609540" d="M10 32Q33 42 54 35V47H10Z"/>"""
for kind, badge_name in [("soundfile", "music"), ("moviefile", "quicktime"), ("webfile", "web")]:
    ICONS[kind] = ICONS["file"] + '<g transform="translate(17 17) scale(.65)">' + ICONS[badge_name] + '</g>'


def document_icon(path):
    extension = path.suffix.casefold()
    if extension in (".png", ".jpg", ".gif", ".bmp", ".tiff", ".jpeg", ".webp", ".tif"):
        return "picture"
    if extension in (".aiff", ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"):
        return "soundfile"
    if extension in (".mov", ".mp4", ".avi", ".dv", ".mkv", ".webm"):
        return "moviefile"
    if extension in (".html", ".htm", ".mhtml"):
        return "webfile"
    return {".pdf": "pdf", ".iso": "disc", ".dmg": "disc", ".eml": "mail"}.get(extension, "file")


@lru_cache(maxsize=128)
def icon(name, size):
    return render(ICONS[name], size, size)


def wallpaper(width, height, graphite):
    deep, mid, light = (("#263142", "#637f95", "#d4e8f0") if graphite
                        else ("#002d93", "#287edf", "#9ceaff"))
    return render(f"""
    <defs>
      <linearGradient id="sky" x1=".25" x2=".8" y2="1">
        <stop stop-color="{deep}"/><stop offset=".48" stop-color="{mid}"/>
        <stop offset="1" stop-color="{light}"/>
      </linearGradient>
      <linearGradient id="veil" x1=".5" x2=".4" y2="1">
        <stop stop-color="white" stop-opacity=".7"/><stop offset=".25" stop-color="{light}" stop-opacity=".46"/>
        <stop offset=".76" stop-color="{mid}" stop-opacity=".2"/><stop offset="1" stop-color="{deep}" stop-opacity=".1"/>
      </linearGradient>
      <radialGradient id="pool" cx=".38" cy=".9" r=".9">
        <stop stop-color="{light}"/><stop offset=".55" stop-color="{mid}"/>
        <stop offset="1" stop-color="{deep}"/>
      </radialGradient>
      <radialGradient id="glow" cx=".73" cy=".46" r=".73">
        <stop stop-color="white" stop-opacity=".82"/><stop offset=".38" stop-color="{light}" stop-opacity=".4"/>
        <stop offset="1" stop-color="{light}" stop-opacity="0"/>
      </radialGradient>
      <linearGradient id="rim" x2="0" y2="1">
        <stop stop-color="{deep}"/><stop offset=".8" stop-color="{mid}"/><stop offset="1" stop-color="{light}"/>
      </linearGradient>
    </defs>
    <rect width="1200" height="800" fill="url(#sky)"/>
    <path fill="url(#pool)" d="M0 0H1200V119C695 -17 512 678 0 376Z"/>
    <path fill="url(#veil)" d="M0 71C325 674 798 -49 1200 127V800H0Z"/>
    <path fill="url(#rim)" opacity=".73" d="M0 83C347 710 764 -18 1200 127V292C672 31 619 838 0 306Z"/>
    <path fill="url(#glow)" d="M0 170C332 701 929 -95 1200 109V800H0Z"/>
    <path fill="url(#veil)" d="M0 293C476 836 699 14 1200 241V800H0Z"/>
    <path fill="url(#pool)" d="M0 417C401 184 920 822 1200 352V800H0Z"/>
    <path fill="url(#veil)" d="M0 419C398 198 951 840 1200 352V806H0Z"/>
    <path fill="url(#sky)" opacity=".73" d="M0 432C445 209 957 832 1200 371V800H0Z"/>
    <path fill="url(#veil)" d="M0 609C425 239 809 906 1200 342V800H0Z"/>
    <path fill="url(#rim)" opacity=".85" d="M0 622C403 249 825 932 1200 342V800H0Z"/>
    <path fill="url(#glow)" d="M0 500C486 872 772 62 1200 247V800H0Z"/>
    <path fill="url(#veil)" d="M0 769C634 712 689 214 1200 105C750 304 797 666 277 800H0Z"/>
    <path fill="url(#sky)" opacity=".32" d="M0 773C645 713 720 207 1200 115V800H0Z"/>
    """, width, height, "0 0 1200 800")

