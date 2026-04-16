# ============================================================
# FILE: wraith.py (Part 3 of 4)
# ============================================================

class StageLayer:
    async def observe(self, page: Page, instruction: str = "") -> list[dict]:
        url = page.url
        title = await page.title()

        interactive_js = """
        () => {
            const elements = [];
            const selectors = 'a, button, input, select, textarea, [role="button"], [onclick], [tabindex]';
            document.querySelectorAll(selectors).forEach((el, i) => {
                if (i > 100) return;
                const rect = el.getBoundingClientRect();
                if (rect.width === 0 || rect.height === 0) return;
                elements.push({
                    tag: el.tagName.toLowerCase(),
                    text: (el.innerText || el.value || el.placeholder || el.getAttribute('aria-label') || '').slice(0, 100),
                    type: el.type || '',
                    href: el.href || '',
                    id: el.id || '',
                    classes: el.className ? el.className.toString().slice(0, 80) : '',
                    role: el.getAttribute('role') || '',
                    idx: i,
                    visible: rect.top >= 0 && rect.top < window.innerHeight,
                });
            });
            return elements;
        }
        """
        try:
            elements = await page.evaluate(interactive_js)
        except Exception:
            elements = []

        try:
            visible_text = await page.evaluate("document.body.innerText")
            visible_text = visible_text[:2000] if visible_text else ""
        except Exception:
            visible_text = ""

        system = """You are a browser observation engine. Given a page's URL, title, interactive elements, and visible text, identify the most relevant actions a user could take.

Return a JSON array of objects, each with:
  - "description": what the action does
  - "selector": a CSS selector or description to find the element
  - "action_type": "click" | "type" | "select" | "scroll" | "navigate"
  - "confidence": 0-1
  - "element_text": the text of the element

Only return the JSON array, no other text."""

        if instruction:
            system += f"\n\nThe user is specifically interested in: {instruction}"

        prompt = f"""URL: {url}
Title: {title}
Visible text (first 2000 chars): {visible_text[:2000]}
Interactive elements: {json.dumps(elements[:50], indent=1)}"""

        result = await self._call_ai(system, prompt, max_tokens=2000)

        try:
            match = re.search(r'\[.*\]', result, re.DOTALL)
            if match:
                return json.loads(match.group())
        except Exception:
            pass
        return []

    async def extract(self, page: Page, instruction: str, schema: dict | None = None) -> dict:
        try:
            visible_text = await page.evaluate("document.body.innerText")
            visible_text = visible_text[:4000] if visible_text else ""
        except Exception:
            visible_text = ""

        url = page.url
        title = await page.title()

        system = """You are a data extraction engine. Given a web page's content, extract the requested information.
Return ONLY valid JSON matching the requested structure. No markdown, no explanation."""

        if schema:
            system += f"\n\nReturn data matching this JSON schema:\n{json.dumps(schema, indent=2)}"

        prompt = f"""URL: {url}
Title: {title}
Instruction: {instruction}

Page content:
{visible_text}"""

        result = await self._call_ai(system, prompt, max_tokens=2000)

        try:
            match = re.search(r'\{.*\}', result, re.DOTALL)
            if match:
                return json.loads(match.group())
        except Exception:
            pass
        return {}

    async def act(self, page: Page, instruction: str, human: HumanLayer | None = None) -> dict:
        observations = await self.observe(page, instruction)

        if not observations:
            return {"success": False, "message": "No actionable elements found"}

        system = """You are a browser action executor. Given an instruction and a list of observed elements, determine which element to interact with and how.

Return JSON only:
{
    "element_index": <index in the observations list>,
    "action": "click" | "type" | "scroll_down" | "scroll_up" | "navigate" | "press_key",
    "value": "<text to type or URL to navigate to, if applicable>",
    "reasoning": "<brief explanation>"
}"""

        prompt = f"""Instruction: {instruction}
Available elements: {json.dumps(observations[:20], indent=1)}
Current URL: {page.url}"""

        result = await self._call_ai(system, prompt, max_tokens=500)

        try:
            match = re.search(r'\{.*\}', result, re.DOTALL)
            if not match:
                return {"success": False, "message": "Could not parse AI response"}

            action = json.loads(match.group())
            idx = action.get("element_index", 0)
            act_type = action.get("action", "click")
            value = action.get("value", "")

            if idx >= len(observations):
                idx = 0

            target = observations[idx]
            selector = target.get("selector", "")

            if act_type == "click":
                if human:
                    await human.click_like_human(page, selector)
                else:
                    await page.click(selector)

            elif act_type == "type" and value:
                if human:
                    await human.type_like_human(page, selector, value)
                else:
                    await page.fill(selector, value)

            elif act_type == "scroll_down":
                if human:
                    await human.scroll_like_human(page, "down")
                else:
                    await page.mouse.wheel(0, 500)

            elif act_type == "scroll_up":
                if human:
                    await human.scroll_like_human(page, "up")
                else:
                    await page.mouse.wheel(0, -500)

            elif act_type == "navigate" and value:
                await page.goto(value, wait_until="domcontentloaded")

            elif act_type == "press_key" and value:
                await page.keyboard.press(value)

            return {
                "success": True,
                "action": act_type,
                "target": target.get("description", selector),
                "reasoning": action.get("reasoning", ""),
            }

        except Exception as e:
            return {"success": False, "message": str(e)}

    async def agent(self, page: Page, goal: str, human: HumanLayer | None = None, witness: SealedChain | None = None, max_steps: int | None = None, on_step: Callable | None = None) -> dict:
        steps_taken = 0
        max_steps = max_steps or self.config.max_agent_steps
        history: list[dict] = []

        while steps_taken < max_steps:
            steps_taken += 1

            url = page.url
            title = await page.title()
            try:
                visible_text = await page.evaluate("document.body.innerText")
                visible_text = (visible_text or "")[:2000]
            except Exception:
                visible_text = ""

            observations = await self.observe(page, goal)

            system = """You are an autonomous browser agent working toward a goal.
Given the current page state, action history, and available elements, decide your next action.

Return JSON only:
{
    "done": true/false,
    "action": "click" | "type" | "scroll_down" | "scroll_up" | "navigate" | "press_key" | "wait" | "extract",
    "target_index": <index in observations, if applicable>,
    "value": "<text to type or URL, if applicable>",
    "reasoning": "<why this action helps achieve the goal>",
    "progress": "<brief summary of progress so far>",
    "result": "<final answer/result if done=true>"
}"""

            prompt = f"""GOAL: {goal}

CURRENT STATE:
URL: {url}
Title: {title}
Step: {steps_taken}/{max_steps}

VISIBLE TEXT:
{visible_text}

AVAILABLE ACTIONS:
{json.dumps(observations[:15], indent=1)}

ACTION HISTORY:
{json.dumps(history[-10:], indent=1)}"""

            result = await self._call_ai(system, prompt, max_tokens=800)

            try:
                match = re.search(r'\{.*\}', result, re.DOTALL)
                if not match:
                    continue

                decision = json.loads(match.group())

                step_record = {"step": steps_taken, "url": url, "decision": decision}
                history.append(step_record)

                if witness:
                    witness.append({"event": "agent_step", "goal": goal, **step_record})

                if on_step:
                    if asyncio.iscoroutinefunction(on_step):
                        await on_step(step_record)
                    else:
                        on_step(step_record)

                if decision.get("done"):
                    return {"success": True, "steps": steps_taken, "result": decision.get("result", ""), "history": history}

                act_type = decision.get("action", "wait")
                target_idx = decision.get("target_index", 0)
                value = decision.get("value", "")

                if act_type == "wait":
                    await asyncio.sleep(1)

                elif act_type == "navigate" and value:
                    await page.goto(value, wait_until="domcontentloaded")

                elif act_type in ("click", "type", "press_key") and observations:
                    if target_idx >= len(observations):
                        target_idx = 0
                    target = observations[target_idx]
                    selector = target.get("selector", "")

                    if act_type == "click":
                        if human:
                            await human.click_like_human(page, selector)
                        else:
                            await page.click(selector, timeout=5000)
                    elif act_type == "type" and value:
                        if human:
                            await human.type_like_human(page, selector, value)
                        else:
                            await page.fill(selector, value)
                    elif act_type == "press_key" and value:
                        await page.keyboard.press(value)

                elif act_type in ("scroll_down", "scroll_up"):
                    direction = "down" if act_type == "scroll_down" else "up"
                    if human:
                        await human.scroll_like_human(page, direction)
                    else:
                        delta = 500 if direction == "down" else -500
                        await page.mouse.wheel(0, delta)

                await asyncio.sleep(random.uniform(0.5, 1.5))

            except Exception as e:
                log.error(f"[agent] Step {steps_taken} error: {e}")
                history.append({"step": steps_taken, "error": str(e)})
                await asyncio.sleep(1)

        return {"success": False, "steps": steps_taken, "result": "Max steps reached without completing goal", "history": history}