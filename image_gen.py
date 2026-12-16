from PIL import Image, ImageDraw, ImageFont
import io

WIDTH = 720
PADDING = 40
BG_COLOR = (26,28,36)
TEXT_COLOR = (240,240,240)
HIGHLIGHT = (102,178,255)

def get_font(size):
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except:
        return ImageFont.load_default(size=size)

def generate_share_image(data:dict) -> bytes:
    """输入parse_replay返回的json，输出png图片二进制"""
    overview = data["overview"]
    games = data["games"][:5]

    lines = []
    lines.append(f"🎮 Steam {overview['year']} 年度回顾")
    lines.append(f"玩家：{overview['persona_name']}")
    lines.append("-"*30)
    lines.append(f"总游戏时长：{overview['total_hours']} 小时")
    lines.append(f"游玩游戏：{overview['games_played']} 款")
    lines.append(f"解锁成就：{overview['total_achievements']} 个")
    lines.append("-"*30)
    lines.append("🔥 TOP5游玩游戏：")
    for idx,g in enumerate(games,1):
        lines.append(f"{idx}. {g['name']} 占比 {g['hours_pct']}%")
    lines.append("-"*30)
    lines.append("💡 由Steam年度回顾小工具生成，分享给好友！")

    font = get_font(28)
    line_height = 52
    total_height = PADDING*2 + len(lines)*line_height

    im = Image.new("RGB", (WIDTH, total_height), BG_COLOR)
    draw = ImageDraw.Draw(im)
    y = PADDING
    for text in lines:
        draw.text((PADDING, y), text, font=font, fill=TEXT_COLOR if not text.startswith("🔥") else HIGHLIGHT)
        y += line_height

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()
