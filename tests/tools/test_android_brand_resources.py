"""Memverifikasi sumber ikon dan splash Android tanpa membangun atau memasang APK."""
from pathlib import Path
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
RES = ROOT / "client/android/app/src/main/res"
ANDROID = "{http://schemas.android.com/apk/res/android}"


def test_launcher_brand_covers_legacy_adaptive_and_monochrome():
    """Ikon lama dan adaptive merujuk vektor Cortex, termasuk mode monochrome Android 13."""
    legacy = ET.parse(RES / "mipmap-anydpi/ic_launcher.xml").getroot()
    assert legacy.tag == "vector"
    assert legacy.attrib[ANDROID + "viewportWidth"] == "120"
    adaptive = ET.parse(RES / "mipmap-anydpi-v26/ic_launcher.xml").getroot()
    assert adaptive.find("foreground").attrib[ANDROID + "drawable"] == "@drawable/cortex_icon_foreground"
    mono = ET.parse(RES / "mipmap-anydpi-v33/ic_launcher.xml").getroot()
    assert mono.find("monochrome").attrib[ANDROID + "drawable"] == "@drawable/cortex_icon_monochrome"
    assert not list(RES.glob("mipmap-*/ic_launcher.png"))


def test_launch_resources_use_brand_in_all_android_modes():
    """Resource launch memiliki background dan logo serta fallback malam tanpa logo Flutter."""
    for qualifier in ("values", "values-night"):
        root = ET.parse(RES / qualifier / "styles.xml").getroot()
        theme = root.find("style[@name='LaunchTheme']")
        assert theme.find("item[@name='android:windowBackground']").text == "@drawable/launch_background"
    for qualifier in ("drawable", "drawable-v21"):
        root = ET.parse(RES / qualifier / "launch_background.xml").getroot()
        assert any(item.get(ANDROID + "drawable") == "@drawable/cortex_mark_reversed" for item in root)
    for qualifier in ("values-v31", "values-night-v31"):
        theme = ET.parse(RES / qualifier / "styles.xml").getroot().find("style[@name='LaunchTheme']")
        assert theme.find("item[@name='android:windowSplashScreenAnimatedIcon']").text == "@drawable/cortex_mark_reversed"
        assert theme.find("item[@name='android:windowSplashScreenBackground']").text == "@color/cortex_launch_background"
