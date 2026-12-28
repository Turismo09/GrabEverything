# youtube needs some javascript solved for every video. on a pc deno does that, here the app's own page does

import itertools
import threading

import yt_dlp  # noqa, fills in the lists below
from yt_dlp.extractor.youtube.jsc._builtin.ejs import EJSBaseJCP
from yt_dlp.extractor.youtube.jsc.provider import JsChallengeProviderError, register_preference, register_provider
from yt_dlp.globals import supported_js_runtimes
from yt_dlp.utils._jsruntime import JsRuntime, JsRuntimeInfo

RUNTIME = ("page", None)
TIMEOUT = 90
waiting = {}  # id: [code, done, answer, error]
wake = None  # tells the page there's something to do
_ids = itertools.count(1)


class PageRuntime(JsRuntime):
    def _info(self):
        return JsRuntimeInfo(name="page", path="", version="1.0", version_tuple=(1, 0), supported=True)


supported_js_runtimes.value["page"] = PageRuntime


def run(code):
    key, done = next(_ids), threading.Event()
    waiting[key] = slot = [code, done, None, None]
    try:
        wake()
        if not done.wait(TIMEOUT):
            raise JsChallengeProviderError("The page took too long. Keep Grab open and try again.")
        if slot[3]:
            raise JsChallengeProviderError(slot[3])
        return slot[2]
    finally:
        waiting.pop(key, None)


def answer(key, out, error):
    slot = waiting.get(key)
    if slot:
        slot[2], slot[3] = out, error
        slot[1].set()


@register_provider
class PageJCP(EJSBaseJCP):
    PROVIDER_NAME = "page"
    PROVIDER_VERSION = "1.0"
    JS_RUNTIME_NAME = "page"

    def _run_js_runtime(self, stdin, /):
        return run(stdin)


@register_preference(PageJCP)
def _first(provider, requests):
    return 2000
