# ============================================================
# FILE: wraith.py (Part 4 of 4)
# ============================================================

class PhantomSession:
    def __init__(self, identity: GhostIdentity, context: BrowserContext):
        self.identity = identity
        self.context = context
        self.pages: list[Page] = []
        self.created_at = datetime.now(timezone.utc).isoformat()

    async def new_page(self) -> Page:
        page = await self.context.new_page()
        self.pages.append(page)
        return page

    async def close(self):
        await self.context.close()


class PhantomLayer:
    def __init__(self, config: WraithConfig, ghost: GhostLayer):
        self.config = config
        self.ghost = ghost
        self.sessions: dict[str, PhantomSession] = {}

    async def summon(self, browser: Browser, name: str | None = None, identity: GhostIdentity | None = None) -> PhantomSession:
        identity = identity or GhostIdentity.generate(name)
        name = identity.name
        identity.save(self.config.identity_dir)

        self.ghost.set_identity(identity)
        opts = self.ghost.context_options()
        context = await browser.new_context(**opts)
        await self.ghost.apply_to_context(context)

        session = PhantomSession(identity=identity, context=context)
        self.sessions[name] = session
        log.info(f"[phantom] Summoned: {name}")
        return session

    async def dismiss(self, name: str):
        if name in self.sessions:
            await self.sessions[name].close()
            del self.sessions[name]

    async def dismiss_all(self):
        for name in list(self.sessions.keys()):
            await self.dismiss(name)


class WitnessLayer:
    def __init__(self, config: WraithConfig, stage: StageLayer):
        self.config = config
        self.stage = stage
        self.witness_chain = SealedChain(config.witness_path)
        self.codebook = SealedChain(config.codebook_path)
        self._last_url = ""

    async def observe_page(self, page: Page) -> dict | None:
        try:
            url = page.url
            title = await page.title()
        except Exception:
            return None

        if url == self._last_url:
            return None
        self._last_url = url

        try:
            dom_text = await page.evaluate("document.body.innerText")
            dom_text = (dom_text or "")[:2000]
        except Exception:
            dom_text = ""

        observation = {"event": "page_observed", "url": url, "title": title, "dom_preview": dom_text[:500]}
        self.witness_chain.append(observation)
        return observation

    async def learn_from_page(self, page: Page, observation: dict) -> list[dict]:
        patterns_found = []
        extracted = await self.stage.extract(
            page,
            instruction="Extract any code patterns, programming concepts, or technical knowledge visible on this page. Include the programming language, a summary of the pattern, and any code snippets.",
            schema={
                "type": "object",
                "properties": {
                    "patterns": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "language": {"type": "string"},
                                "pattern_type": {"type": "string"},
                                "code_snippet": {"type": "string"},
                                "explanation": {"type": "string"},
                            },
                        },
                    },
                },
            },
        )

        for pattern in extracted.get("patterns", []):
            entry = {"event": "pattern_learned", "source_url": observation["url"], "source_title": observation["title"], **pattern}
            self.codebook.append(entry)
            patterns_found.append(entry)

        return patterns_found

    def search_codebook(self, query: str, limit: int = 10) -> list[dict]:
        return self.codebook.search(query, limit)

    def codebook_stats(self) -> dict:
        entries = self.codebook.read_all()
        languages = list(set(e.get("language", "unknown") for e in entries))
        return {"entries": len(entries), "languages": languages}


class NetworkLayer:
    TRACKER_PATTERNS = ["**/google-analytics.com/**", "**/googletagmanager.com/**", "**/facebook.net/**"]

    def __init__(self, config: WraithConfig):
        self.config = config
        self.intercepted: list[dict] = []
        self.blocked_count = 0

    async def attach(self, context_or_page: Union[BrowserContext, Page], block_trackers: bool = True):
        if block_trackers and self.config.stealth_level in ("full", "paranoid"):
            for pattern in self.TRACKER_PATTERNS:
                await context_or_page.route(pattern, self._block_tracker)

        if isinstance(context_or_page, Page):
            context_or_page.on("request", self._on_request)

    async def _block_tracker(self, route: Route):
        self.blocked_count += 1
        await route.abort()

    def _on_request(self, request: Request):
        if any(x in request.resource_type for x in ("xhr", "fetch")):
            self.intercepted.append({"ts": datetime.now(timezone.utc).isoformat(), "method": request.method, "url": request.url[:200], "type": request.resource_type})


class Wraith:
    def __init__(self, config: WraithConfig | None = None):
        self.config = config or WraithConfig()
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._http: httpx.AsyncClient | None = None
        self.ghost = GhostLayer(self.config)
        self.human = HumanLayer(self.config)
        self.stage: StageLayer | None = None
        self.phantom: PhantomLayer | None = None
        self.witness: WitnessLayer | None = None
        self.network = NetworkLayer(self.config)

    async def __aenter__(self):
        self._pw = await async_playwright().start()
        self._http = httpx.AsyncClient()
        self.stage = StageLayer(self.config, self._http)
        self.phantom = PhantomLayer(self.config, self.ghost)
        self.witness = WitnessLayer(self.config, self.stage)
        return self

    async def __aexit__(self, *args):
        if self.phantom:
            await self.phantom.dismiss_all()
        if self._http:
            await self._http.aclose()
        if self._pw:
            await self._pw.stop()

    async def possess(self, cdp_url: str | None = None) -> Page:
        url = cdp_url or self.config.cdp_url
        self._browser = await self._pw.chromium.connect_over_cdp(url)
        contexts = self._browser.contexts
        if not contexts:
            raise RuntimeError("No browser contexts found")
        pages = contexts[0].pages
        if not pages:
            raise RuntimeError("No pages found")
        page = pages[-1]
        await self.ghost.apply_to_page(page)
        await self.network.attach(page)
        return page

    async def summon(self, name: str | None = None, identity: GhostIdentity | None = None) -> Page:
        if not self._browser:
            self._browser = await self._pw.chromium.launch(
                headless=self.config.headless,
                args=["--disable-blink-features=AutomationControlled", "--disable-infobars"],
            )
        session = await self.phantom.summon(self._browser, name, identity)
        page = await session.new_page()
        await self.network.attach(session.context)
        await self.network.attach(page)
        return page

    async def observe(self, page: Page, instruction: str = "") -> list[dict]:
        return await self.stage.observe(page, instruction)

    async def extract(self, page: Page, instruction: str, schema: dict | None = None) -> dict:
        return await self.stage.extract(page, instruction, schema)

    async def act(self, page: Page, instruction: str, stealth: bool = True) -> dict:
        human = self.human if stealth else None
        return await self.stage.act(page, instruction, human)

    async def agent(self, page: Page, goal: str, stealth: bool = True, max_steps: int | None = None, on_step: Callable | None = None) -> dict:
        human = self.human if stealth else None
        witness_chain = self.witness.witness_chain if self.witness else None
        return await self.stage.agent(page, goal, human=human, witness=witness_chain, max_steps=max_steps, on_step=on_step)

    async def shadow(self, page: Page, learn: bool = True):
        print(f"\n{'='*60}\n  WRAITH — SHADOW MODE\n  Learning: {'ON' if learn else 'OFF'}\n  Codebook: {self.witness.codebook_stats()}\n{'='*60}\n")

        while True:
            try:
                obs = await self.witness.observe_page(page)
                if obs:
                    ts = obs.get("_ts", "")[:19]
                    url = obs.get("url", "")[:70]
                    print(f"  [{ts}] {url}")

                    if learn:
                        patterns = await self.witness.learn_from_page(page, obs)
                        for p in patterns:
                            lang = p.get("language", "?")
                            ptype = p.get("pattern_type", "?")
                            print(f"  Learned: [{lang}] {ptype}")

                await asyncio.sleep(self.config.observe_interval)
            except KeyboardInterrupt:
                break
            except Exception as e:
                log.error(f"[shadow] Error: {e}")
                await asyncio.sleep(self.config.observe_interval)

        print(f"\n  Codebook: {self.witness.codebook_stats()}")


async def main_haunt(config: WraithConfig, goal: str):
    async with Wraith(config) as w:
        page = await w.possess()
        print(f"\n  HAUNT MODE — Goal: {goal}\n  Possessed: {page.url}\n")
        result = await w.agent(page, goal, on_step=lambda s: print(f"  Step {s['step']}: {s.get('decision', {}).get('action', '?')}"))
        print(f"\n  Result: {'SUCCESS' if result['success'] else 'FAILED'} ({result['steps']} steps)")


async def main_shadow(config: WraithConfig, learn: bool):
    async with Wraith(config) as w:
        page = await w.possess()
        await w.shadow(page, learn=learn)


async def main_summon(config: WraithConfig, url: str, goal: str | None):
    async with Wraith(config) as w:
        page = await w.summon("wraith-0")
        if url:
            await page.goto(url)
        if goal:
            result = await w.agent(page, goal)
            print(f"\n  Result: {'SUCCESS' if result['success'] else 'FAILED'}")
        else:
            input("  Press Enter to close...")


def main():
    parser = argparse.ArgumentParser(description="WRAITH — Unified Browser Intelligence Engine")
    parser.add_argument("--haunt", metavar="GOAL", help="Autonomous agent mode")
    parser.add_argument("--shadow", action="store_true", help="Observation/learning mode")
    parser.add_argument("--summon", action="store_true", help="Launch new stealth session")
    parser.add_argument("--url", default="", help="URL to navigate to")
    parser.add_argument("--goal", default="", help="Goal for agent")
    parser.add_argument("--cdp", default="http://localhost:9222", help="CDP URL")
    parser.add_argument("--stealth", choices=["off", "basic", "full", "paranoid"], default="full")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--no-learn", action="store_true")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG)
    else:
        logging.basicConfig(level=logging.INFO)

    config = WraithConfig(cdp_url=args.cdp, stealth_level=args.stealth, headless=args.headless)

    if args.haunt:
        asyncio.run(main_haunt(config, args.haunt))
    elif args.shadow:
        asyncio.run(main_shadow(config, learn=not args.no_learn))
    elif args.summon:
        asyncio.run(main_summon(config, args.url, args.goal or None))
    else:
        parser.print_help()


if __name__ == "__main__":
    main()