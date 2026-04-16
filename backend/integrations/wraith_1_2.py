# ============================================================
# FILE: wraith.py (Part 2 of 4)
# ============================================================

class GhostLayer:
    STEALTH_SCRIPT = """
    () => {
        const config = window.__wraith_ghost_config || {};

        Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
        delete navigator.__proto__.webdriver;

        Object.defineProperty(navigator, 'plugins', {
            get: () => {
                const plugins = [
                    { name: 'Chrome PDF Plugin', filename: 'internal-pdf-viewer',
                      description: 'Portable Document Format' },
                    { name: 'Chrome PDF Viewer', filename: 'mhjfbmdgcfjbbpaeojofohoefgiehjai',
                      description: '' },
                ];
                const pluginArray = Object.create(PluginArray.prototype);
                plugins.forEach((p, i) => {
                    const plugin = Object.create(Plugin.prototype);
                    Object.defineProperties(plugin, {
                        name: { value: p.name }, filename: { value: p.filename },
                        description: { value: p.description }, length: { value: 1 },
                    });
                    pluginArray[i] = plugin;
                });
                Object.defineProperty(pluginArray, 'length', { value: plugins.length });
                return pluginArray;
            }
        });

        if (config.locale) {
            Object.defineProperty(navigator, 'languages', {
                get: () => [config.locale, config.locale.split('-')[0]],
            });
        }

        if (config.platform) {
            Object.defineProperty(navigator, 'platform', { get: () => config.platform });
        }

        if (config.hardwareConcurrency) {
            Object.defineProperty(navigator, 'hardwareConcurrency', {
                get: () => config.hardwareConcurrency,
            });
        }

        if (config.webglVendor && config.webglRenderer) {
            const getParameterOrig = WebGLRenderingContext.prototype.getParameter;
            WebGLRenderingContext.prototype.getParameter = function(param) {
                if (param === 0x9245) return config.webglVendor;
                if (param === 0x9246) return config.webglRenderer;
                return getParameterOrig.call(this, param);
            };
        }

        const toDataURLOrig = HTMLCanvasElement.prototype.toDataURL;
        HTMLCanvasElement.prototype.toDataURL = function(type) {
            const ctx = this.getContext('2d');
            if (ctx) {
                const style = ctx.fillStyle;
                ctx.fillStyle = 'rgba(0,0,1,0.003)';
                ctx.fillRect(0, 0, 1, 1);
                ctx.fillStyle = style;
            }
            return toDataURLOrig.apply(this, arguments);
        };

        console.debug('[wraith:ghost] stealth layer active');
    }
    """

    def __init__(self, config: WraithConfig):
        self.config = config
        self.identity: GhostIdentity | None = None

    def set_identity(self, identity: GhostIdentity):
        self.identity = identity

    async def apply_to_context(self, context: BrowserContext):
        if self.config.stealth_level == "off":
            return

        identity = self.identity or GhostIdentity.generate()
        self.identity = identity

        ghost_config = {
            "locale": identity.locale,
            "platform": identity.platform,
            "hardwareConcurrency": identity.hardware_concurrency,
            "deviceMemory": identity.device_memory,
            "maxTouchPoints": identity.max_touch_points,
            "webglVendor": identity.webgl_vendor,
            "webglRenderer": identity.webgl_renderer,
        }

        config_script = f"window.__wraith_ghost_config = {json.dumps(ghost_config)};"
        await context.add_init_script(config_script)
        await context.add_init_script(self.STEALTH_SCRIPT)

        if self.config.stealth_level == "paranoid":
            fingerprint_domains = ["**/fp.js", "**/fingerprint*.js", "**/fpjs*"]
            for pattern in fingerprint_domains:
                await context.route(pattern, lambda route: route.abort())

        log.info(f"[ghost] Stealth applied: {identity.name}")

    async def apply_to_page(self, page: Page):
        if self.config.stealth_level == "off":
            return

        identity = self.identity or GhostIdentity.generate()
        self.identity = identity

        ghost_config = {
            "locale": identity.locale,
            "platform": identity.platform,
            "hardwareConcurrency": identity.hardware_concurrency,
            "deviceMemory": identity.device_memory,
            "maxTouchPoints": identity.max_touch_points,
            "webglVendor": identity.webgl_vendor,
            "webglRenderer": identity.webgl_renderer,
        }

        await page.evaluate(f"window.__wraith_ghost_config = {json.dumps(ghost_config)}")
        await page.evaluate(self.STEALTH_SCRIPT)

    def context_options(self) -> dict:
        identity = self.identity or GhostIdentity.generate()
        self.identity = identity

        opts: dict[str, Any] = {
            "user_agent": identity.user_agent,
            "viewport": identity.viewport,
            "locale": identity.locale,
            "timezone_id": identity.timezone_id,
            "color_scheme": identity.color_scheme,
            "permissions": ["geolocation"],
            "java_script_enabled": True,
        }

        if self.config.stealth_level in ("full", "paranoid"):
            opts["ignore_https_errors"] = True
            opts["bypass_csp"] = True

        return opts


# ═══════════════════════════════════════════════════════════════
#  HUMAN LAYER — Realistic input simulation
# ═══════════════════════════════════════════════════════════════

class HumanLayer:
    def __init__(self, config: WraithConfig):
        self.config = config

    async def type_like_human(self, page: Page, selector: str, text: str):
        await page.click(selector)
        for char in text:
            delay = random.uniform(*self.config.typing_delay_range)
            if random.random() < 0.05:
                delay += random.uniform(200, 600)
            if random.random() < 0.02 and len(text) > 10:
                wrong_char = random.choice("abcdefghijklmnopqrstuvwxyz")
                await page.keyboard.type(wrong_char, delay=delay)
                await asyncio.sleep(random.uniform(0.1, 0.3))
                await page.keyboard.press("Backspace")
                await asyncio.sleep(random.uniform(0.05, 0.15))
            await page.keyboard.type(char, delay=delay)

    async def click_like_human(self, page: Page, selector: str):
        element = await page.query_selector(selector)
        if not element:
            await page.click(selector)
            return

        box = await element.bounding_box()
        if box:
            x = box["x"] + box["width"] * random.uniform(0.3, 0.7)
            y = box["y"] + box["height"] * random.uniform(0.3, 0.7)
            await asyncio.sleep(random.uniform(*self.config.act_delay_range))
            await page.mouse.click(x, y)
        else:
            await page.click(selector)

    async def scroll_like_human(self, page: Page, direction: str = "down", amount: int = 3):
        for _ in range(amount):
            delta = random.randint(200, 500) * (1 if direction == "down" else -1)
            await page.mouse.wheel(0, delta)
            await asyncio.sleep(random.uniform(0.2, 0.8))

    async def wait_human(self):
        await asyncio.sleep(random.uniform(*self.config.act_delay_range))


# ═══════════════════════════════════════════════════════════════
#  STAGE LAYER — AI-powered browser actions
# ═══════════════════════════════════════════════════════════════

class StageLayer:
    def __init__(self, config: WraithConfig, http_client: httpx.AsyncClient):
        self.config = config
        self.client = http_client

    @staticmethod
    def _backoff_with_jitter(attempt: int, base: float = 1.0, cap: float = 20.0) -> float:
        exponential = min(cap, base * (2 ** max(0, attempt - 1)))
        jitter = random.uniform(0.0, exponential * 0.35)
        return exponential + jitter

    async def _call_ai(self, system: str, prompt: str, max_tokens: int = 1500) -> str:
        if not self.config.ai_api_key:
            log.warning("[stage] No AI API key configured")
            return "{}"

        base = self.config.ai_api_base.rstrip("/")

        if self.config.ai_provider == "anthropic":
            headers = {"x-api-key": self.config.ai_api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
            payload = {"model": self.config.ai_model, "max_tokens": max_tokens, "temperature": self.config.agent_temperature, "system": system, "messages": [{"role": "user", "content": prompt}]}
            url = f"{base}/messages"
        else:
            headers = {"Authorization": f"Bearer {self.config.ai_api_key}", "Content-Type": "application/json"}
            payload = {"model": self.config.ai_model, "max_tokens": max_tokens, "temperature": self.config.agent_temperature, "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
            url = f"{base}/chat/completions"

        max_attempts = 5

        for attempt in range(1, max_attempts + 1):
            log.info("[stage] AI attempt=%s/%s provider=%s model=%s", attempt, max_attempts, self.config.ai_provider, self.config.ai_model)
            try:
                resp = await self.client.post(url, headers=headers, json=payload, timeout=60)

                status_code = resp.status_code
                if status_code == 429 or status_code >= 500:
                    log.warning("[stage] Retryable HTTP status=%s on attempt=%s", status_code, attempt)
                    if attempt >= max_attempts:
                        resp.raise_for_status()
                    delay = self._backoff_with_jitter(attempt)
                    log.info("[stage] Sleeping %.2fs before retry", delay)
                    await asyncio.sleep(delay)
                    continue

                if 400 <= status_code < 500:
                    log.error("[stage] Non-retryable HTTP status=%s body=%s", status_code, (resp.text or "")[:400])
                    resp.raise_for_status()

                resp.raise_for_status()
                data = resp.json()
                if self.config.ai_provider == "anthropic":
                    return data["content"][0]["text"]
                return data["choices"][0]["message"]["content"]

            except (httpx.TimeoutException, httpx.NetworkError) as e:
                log.warning("[stage] Transient network/timeout error attempt=%s: %s", attempt, e)
                if attempt >= max_attempts:
                    log.error("[stage] Exhausted retries after network/timeout errors")
                    return "{}"
                delay = self._backoff_with_jitter(attempt)
                log.info("[stage] Sleeping %.2fs before retry", delay)
                await asyncio.sleep(delay)

            except httpx.HTTPStatusError as e:
                status_code = e.response.status_code if e.response is not None else None
                if status_code == 429 or (status_code is not None and status_code >= 500):
                    log.warning("[stage] Retryable HTTPStatusError status=%s attempt=%s", status_code, attempt)
                    if attempt >= max_attempts:
                        log.error("[stage] Exhausted retries for HTTP status=%s", status_code)
                        return "{}"
                    delay = self._backoff_with_jitter(attempt)
                    log.info("[stage] Sleeping %.2fs before retry", delay)
                    await asyncio.sleep(delay)
                    continue

                log.error("[stage] Non-retryable HTTPStatusError status=%s error=%s", status_code, e)
                return "{}"

            except Exception as e:
                log.error("[stage] AI call failed with non-retryable error: %s", e)
                return "{}"

        return "{}"