"""
Page Scanner
Scans a web page to discover all form fields (inputs, selects, textareas, file inputs)
and classifies each using the FieldDetector.
This is the bridge between Playwright DOM inspection and field classification.
"""
from __future__ import annotations

import asyncio
import logging
from typing import List, Union

from playwright.async_api import Page, Frame, ElementHandle

from company_apply.field_detector import (
    DetectedField,
    FieldType,
    classify_field,
    build_selector,
)

logger = logging.getLogger("company_apply.page_scanner")


# ── CSS selectors for form elements ──────────────────────────────────────

FORM_ELEMENT_SELECTOR = (
    "input:not([type='hidden']):not([type='submit']):not([type='button']):not([type='image']), "
    "select, "
    "textarea, "
    "input[type='file']"
)


class PageScanner:
    """Discovers and classifies all form fields on a page."""

    async def scan(self, context: Union[Page, Frame]) -> List[DetectedField]:
        """
        Scan the page/frame for all form fields.
        Returns a list of DetectedField objects with their classifications.
        """
        detected: List[DetectedField] = []

        try:
            elements = await context.query_selector_all(FORM_ELEMENT_SELECTOR)
            logger.info(f"Found {len(elements)} form elements on page")
        except Exception as e:
            logger.error(f"Failed to query form elements: {e}")
            return detected

        for idx, el in enumerate(elements):
            try:
                field = await self._inspect_element(context, el, idx)
                if field:
                    detected.append(field)
            except Exception as e:
                logger.debug(f"Error inspecting element {idx}: {e}")
                continue

        # Log summary
        classified = [f for f in detected if f.field_type != FieldType.UNKNOWN]
        logger.info(
            f"Scan complete: {len(detected)} fields found, "
            f"{len(classified)} classified, "
            f"{len(detected) - len(classified)} unknown"
        )
        for f in classified:
            logger.info(
                f"  → {f.field_type.value:25s} | "
                f"confidence={f.confidence:.2f} | "
                f"label={f.label_text!r:30s} | "
                f"selector={f.element_selector}"
            )

        return detected

    async def _inspect_element(
        self,
        context: Union[Page, Frame],
        el: ElementHandle,
        idx: int,
    ) -> DetectedField | None:
        """Inspect a single form element and classify it."""

        # Skip invisible elements
        try:
            if not await el.is_visible():
                return None
        except Exception:
            return None

        # Gather attributes
        tag = await self._get_tag(el)
        input_type = (await el.get_attribute("type") or "text").strip().lower()
        name_attr = (await el.get_attribute("name") or "").strip()
        id_attr = (await el.get_attribute("id") or "").strip()
        placeholder = (await el.get_attribute("placeholder") or "").strip()
        aria_label = (await el.get_attribute("aria-label") or "").strip()
        required = await el.get_attribute("required") is not None
        autocomplete = (await el.get_attribute("autocomplete") or "").strip()

        # Try to get current value
        current_value = ""
        try:
            current_value = await el.input_value()
        except Exception:
            pass

        # Find associated label text
        label_text = await self._find_label(context, el, id_attr, name_attr)

        # Also check aria-describedby for additional context
        aria_desc = ""
        aria_desc_id = await el.get_attribute("aria-describedby")
        if aria_desc_id:
            try:
                desc_el = await context.query_selector(f"#{aria_desc_id}")
                if desc_el:
                    aria_desc = (await desc_el.inner_text()).strip()
            except Exception:
                pass

        # Get options for select elements
        options: list[str] = []
        if tag == "select":
            options = await self._get_select_options(el)

        # Classify the field
        field_type, confidence = classify_field(
            label=label_text,
            placeholder=placeholder,
            name_attr=name_attr,
            id_attr=id_attr,
            input_type=input_type,
            aria_label=aria_label or aria_desc,
        )

        # Also use autocomplete hint if classification was uncertain
        if field_type == FieldType.UNKNOWN and autocomplete:
            field_type, confidence = self._classify_from_autocomplete(autocomplete)

        selector = build_selector(tag, id_attr, name_attr, idx)

        return DetectedField(
            field_type=field_type,
            element_selector=selector,
            element_tag=tag,
            input_type=input_type,
            label_text=label_text,
            placeholder=placeholder,
            name_attr=name_attr,
            id_attr=id_attr,
            is_required=required,
            confidence=confidence,
            current_value=current_value,
            options=options,
        )

    async def _get_tag(self, el: ElementHandle) -> str:
        """Get the lowercase tag name of an element."""
        try:
            tag = await el.evaluate("el => el.tagName.toLowerCase()")
            return tag
        except Exception:
            return "input"

    async def _find_label(
        self,
        context: Union[Page, Frame],
        el: ElementHandle,
        id_attr: str,
        name_attr: str,
    ) -> str:
        """Find the label text associated with a form element."""

        # 1. Try <label for="id">
        if id_attr:
            try:
                label_el = await context.query_selector(f"label[for='{id_attr}']")
                if label_el:
                    return (await label_el.inner_text()).strip()
            except Exception:
                pass

        # 2. Try parent <label>
        try:
            parent_label = await el.evaluate("""
                el => {
                    let parent = el.closest('label');
                    if (parent) return parent.innerText.trim();
                    return '';
                }
            """)
            if parent_label:
                return parent_label
        except Exception:
            pass

        # 3. Try preceding sibling label or text
        try:
            preceding_text = await el.evaluate("""
                el => {
                    // Check previous sibling
                    let prev = el.previousElementSibling;
                    if (prev && (prev.tagName === 'LABEL' || prev.tagName === 'SPAN' || prev.tagName === 'DIV' || prev.tagName === 'P')) {
                        return prev.innerText.trim();
                    }
                    // Check parent's previous sibling
                    let parentPrev = el.parentElement?.previousElementSibling;
                    if (parentPrev) {
                        return parentPrev.innerText.trim();
                    }
                    // Check closest form-group / field-wrapper label
                    let wrapper = el.closest('.form-group, .field-wrapper, .form-field, .input-group, [class*="field"], [class*="form-row"]');
                    if (wrapper) {
                        let lbl = wrapper.querySelector('label, .label, .field-label, [class*="label"]');
                        if (lbl) return lbl.innerText.trim();
                    }
                    return '';
                }
            """)
            if preceding_text:
                return preceding_text
        except Exception:
            pass

        return ""

    async def _get_select_options(self, el: ElementHandle) -> list[str]:
        """Get the text of all <option> elements in a <select>."""
        try:
            options = await el.query_selector_all("option")
            texts = []
            for opt in options:
                txt = (await opt.inner_text()).strip()
                if txt and txt.lower() not in ("select", "choose", "-- select --", ""):
                    texts.append(txt)
            return texts
        except Exception:
            return []

    def _classify_from_autocomplete(self, autocomplete: str) -> tuple[FieldType, float]:
        """Use the HTML autocomplete attribute as a classification hint."""
        ac_map = {
            "given-name": (FieldType.FIRST_NAME, 0.85),
            "family-name": (FieldType.LAST_NAME, 0.85),
            "name": (FieldType.FULL_NAME, 0.80),
            "email": (FieldType.EMAIL, 0.90),
            "tel": (FieldType.PHONE, 0.85),
            "address-line1": (FieldType.ADDRESS, 0.80),
            "address-level2": (FieldType.CITY, 0.80),
            "address-level1": (FieldType.STATE, 0.80),
            "postal-code": (FieldType.ZIP_CODE, 0.85),
            "country-name": (FieldType.COUNTRY, 0.80),
            "organization": (FieldType.CURRENT_COMPANY, 0.70),
            "url": (FieldType.WEBSITE, 0.65),
        }
        return ac_map.get(autocomplete.lower(), (FieldType.UNKNOWN, 0.0))
