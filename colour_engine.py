
import colorsys
import re


HEX_PATTERN = re.compile(r"^#?[0-9a-fA-F]{6}$")


def normalize_hex(value):
    """Validate and normalize a six-digit HEX colour."""
    if not isinstance(value, str) or not HEX_PATTERN.fullmatch(value.strip()):
        raise ValueError("Enter a valid six-digit HEX colour, e.g. #608040.")

    value = value.strip().lstrip("#")
    return "#" + value.upper()


def hex_to_rgb(hex_colour):
    """Convert HEX to RGB."""
    hex_colour = normalize_hex(hex_colour)[1:]

    return tuple(
        int(hex_colour[i:i + 2], 16)
        for i in (0, 2, 4)
    )


def rgb_to_hex(rgb):
    """Convert RGB values to HEX."""
    return "#{:02X}{:02X}{:02X}".format(
        *(max(0, min(255, round(value))) for value in rgb)
    )


def get_hsl(hex_colour):
    """Return hue, saturation and lightness."""
    r, g, b = hex_to_rgb(hex_colour)

    h, l, s = colorsys.rgb_to_hls(
        r / 255, g / 255, b / 255
    )

    return h * 360, s * 100, l * 100


def hsl_to_hex(hue, saturation, lightness):
    """Convert HSL values into a HEX colour."""
    r, g, b = colorsys.hls_to_rgb(
        (hue % 360) / 360,
        max(0, min(100, lightness)) / 100,
        max(0, min(100, saturation)) / 100,
    )

    return rgb_to_hex((r * 255, g * 255, b * 255))


def relative_luminance(hex_colour):
    """Calculate WCAG relative luminance."""
    rgb = hex_to_rgb(hex_colour)

    channels = []

    for value in rgb:
        value = value / 255

        if value <= 0.04045:
            value = value / 12.92
        else:
            value = ((value + 0.055) / 1.055) ** 2.4

        channels.append(value)

    return (
        0.2126 * channels[0]
        + 0.7152 * channels[1]
        + 0.0722 * channels[2]
    )


def contrast_ratio(colour1, colour2):
    """Calculate the WCAG contrast ratio between two colours."""
    lum1 = relative_luminance(colour1)
    lum2 = relative_luminance(colour2)

    lighter = max(lum1, lum2)
    darker = min(lum1, lum2)

    return round((lighter + 0.05) / (darker + 0.05), 2)


def generate_candidates(source_colour):
    """
    Generate candidate colours using colour science.
    These are candidates, not AI-generated recommendations.
    """
    source_colour = normalize_hex(source_colour)

    hue, saturation, lightness = get_hsl(source_colour)

    candidates = {
        "#000000",
        "#FFFFFF",
        hsl_to_hex(hue + 180, saturation, lightness),
        hsl_to_hex(hue + 180, max(25, saturation * 0.65),
                   min(85, lightness + 15)),
        hsl_to_hex(hue - 30, saturation, lightness),
        hsl_to_hex(hue + 30, saturation, lightness),
        hsl_to_hex(hue + 120, saturation, lightness),
        hsl_to_hex(hue + 240, saturation, lightness),
        hsl_to_hex(hue, saturation, max(10, lightness - 25)),
        hsl_to_hex(hue, saturation, min(95, lightness + 25)),
    }

    candidates.discard(source_colour)

    return sorted(candidates)


def recommend_candidates(source_colour):
    """
    Score candidate colours using measurable colour properties.

    AI reasoning will be added in a later step.
    """
    source_colour = normalize_hex(source_colour)
    source_hue, source_sat, source_light = get_hsl(source_colour)

    results = []

    for candidate in generate_candidates(source_colour):
        hue, saturation, lightness = get_hsl(candidate)

        hue_distance = abs(hue - source_hue)
        hue_distance = min(hue_distance, 360 - hue_distance)

        ratio = contrast_ratio(source_colour, candidate)

        results.append({
            "hex": candidate,
            "contrast_ratio": ratio,
            "hue_difference": round(hue_distance, 1),
            "saturation": round(saturation, 1),
            "lightness": round(lightness, 1),
            "wcag_aa_normal_text": ratio >= 4.5,
            "wcag_aaa_normal_text": ratio >= 7.0,
        })

    # Highest contrast first.
    results.sort(
        key=lambda item: item["contrast_ratio"],
        reverse=True
    )

    return results


if __name__ == "__main__":
    colour = "#608040"

    print("Source colour:", normalize_hex(colour))
    print("RGB:", hex_to_rgb(colour))
    print("HSL:", get_hsl(colour))
    print("\nTop candidate colours:")

    for item in recommend_candidates(colour)[:5]:
        print(
            item["hex"],
            "| Contrast:", item["contrast_ratio"],
            "| WCAG AA:", item["wcag_aa_normal_text"]
        )
