"""
Form Filler
Maps detected form fields to user profile data and fills them via Playwright.
Handles text inputs, selects, radio buttons, checkboxes, and file uploads.
"""
from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Optional, Union

from playwright.async_api import Page, Frame, ElementHandle

from company_apply.field_detector import FieldType, DetectedField
from company_apply.profile_config import ApplicantProfile

logger = logging.getLogger("company_apply.form_filler")


class FormFiller:
    """Fills form fields on a page based on field classification and user profile."""

    def __init__(self, profile: ApplicantProfile):
        self.profile = profile
        self._field_value_map = self._build_value_map()

    def _build_value_map(self) -> dict[FieldType, str]:
        """Map each FieldType to the string value from the profile."""
        p = self.profile
        return {
            # Identity
            FieldType.FIRST_NAME: p.first_name,
            FieldType.LAST_NAME: p.last_name,
            FieldType.FULL_NAME: p.full_name,
            FieldType.EMAIL: p.email,
            FieldType.PHONE: p.phone_number,
            FieldType.PHONE_COUNTRY_CODE: p.phone_country_code,

            # Location
            FieldType.CITY: p.current_city,
            FieldType.STATE: p.current_state,
            FieldType.COUNTRY: p.country,
            FieldType.ZIP_CODE: p.zip_code,
            FieldType.ADDRESS: p.address,

            # Professional
            FieldType.CURRENT_COMPANY: p.current_company,
            FieldType.CURRENT_TITLE: p.current_title,
            FieldType.EXPERIENCE_YEARS: str(p.total_experience_years),
            FieldType.LINKEDIN: p.linkedin_url,
            FieldType.GITHUB: p.github_url,
            FieldType.PORTFOLIO: p.portfolio_url,
            FieldType.WEBSITE: p.portfolio_url,
            FieldType.NOTICE_PERIOD: f"{p.notice_period_days} days" if p.notice_period_days else "Immediate",
            FieldType.CURRENT_CTC: p.current_ctc_lpa,
            FieldType.EXPECTED_CTC: p.expected_ctc_lpa,
            FieldType.SALARY_EXPECTATION: p.expected_ctc_lpa,

            # Education
            FieldType.DEGREE: p.highest_degree,
            FieldType.DEGREE_FIELD: p.degree_field,
            FieldType.UNIVERSITY: p.university,
            FieldType.GRADUATION_YEAR: p.graduation_year,

            # Cover letter
            FieldType.COVER_LETTER: p.cover_letter,

            # Work Authorization
            FieldType.AUTHORIZED_TO_WORK: "Yes" if p.authorized_to_work else "No",
            FieldType.VISA_SPONSORSHIP: "Yes" if p.require_visa_sponsorship else "No",

            # Diversity
            FieldType.GENDER: p.gender or "Prefer not to say",
            FieldType.VETERAN_STATUS: p.veteran_status or "Prefer not to say",
            FieldType.DISABILITY_STATUS: p.disability_status or "Prefer not to say",
            FieldType.ETHNICITY: p.ethnicity or "Prefer not to say",

            # Misc
            FieldType.WILLING_TO_RELOCATE: "Yes" if p.willing_to_relocate else "No",
            FieldType.AVAILABLE_START_DATE: p.available_start_date,
            FieldType.WORK_TYPE: p.preferred_work_type,
            FieldType.HEAR_ABOUT: p.hear_about_source,
            FieldType.SKILLS: ", ".join(p.primary_skills),
        }

    def get_value(self, field_type: FieldType) -> str:
        """Get the profile value for a given field type."""
        return self._field_value_map.get(field_type, "")

    # ── Fill a single field ───────────────────────────────────────────────

    async def fill_field(
        self,
        context: Union[Page, Frame],
        detected: DetectedField,
    ) -> bool:
        """
        Fill a single detected field. Returns True if successfully filled.
        """
        # Skip unknown fields
        if detected.field_type == FieldType.UNKNOWN:
            logger.debug(f"Skipping unknown field: {detected.label_text!r}")
            return False

        # Handle file uploads separately
        if detected.field_type in (FieldType.RESUME_UPLOAD, FieldType.COVER_LETTER_UPLOAD):
            return await self._handle_file_upload(context, detected)

        value = self.get_value(detected.field_type)
        if not value:
            logger.debug(f"No value configured for {detected.field_type.value}, skipping")
            return False

        try:
            element = await self._find_element(context, detected)
            if not element:
                logger.warning(f"Could not find element for {detected.field_type.value}")
                return False

            # Route to appropriate handler based on element type
            tag = detected.element_tag.lower()
            input_type = detected.input_type.lower()

            if tag == "select":
                return await self._fill_select(element, value, detected)
            elif tag == "textarea":
                return await self._fill_text(element, value, detected)
            elif tag == "input":
                if input_type in ("radio", "checkbox"):
                    return await self._fill_choice(context, element, value, detected)
                else:
                    return await self._fill_text(element, value, detected)
            else:
                # Could be a div with contenteditable or custom component
                return await self._fill_text(element, value, detected)

        except Exception as e:
            logger.error(f"Error filling {detected.field_type.value}: {e}")
            return False

    # ── Fill all fields on a page ─────────────────────────────────────────

    async def fill_all_fields(
        self,
        context: Union[Page, Frame],
        detected_fields: list[DetectedField],
    ) -> dict[str, bool]:
        """
        Fill all detected fields. Returns {field_type: success} map.
        """
        results: dict[str, bool] = {}
        for detected in detected_fields:
            if detected.field_type == FieldType.UNKNOWN:
                continue

            # Don't re-fill fields that already have values
            if detected.current_value and detected.field_type not in (
                FieldType.RESUME_UPLOAD, FieldType.COVER_LETTER_UPLOAD,
            ):
                logger.info(f"Field {detected.field_type.value} already has value: {detected.current_value!r}")
                results[detected.field_type.value] = True
                continue

            success = await self.fill_field(context, detected)
            results[detected.field_type.value] = success

            if success:
                logger.info(f"✅ Filled {detected.field_type.value}")
            else:
                logger.warning(f"❌ Failed to fill {detected.field_type.value}")

            # Small delay between fills to mimic human behavior
            await asyncio.sleep(0.3)

        return results

    # ── Private helpers ───────────────────────────────────────────────────

    async def _find_element(
        self, context: Union[Page, Frame], detected: DetectedField,
    ) -> Optional[ElementHandle]:
        """Find the element on the page using the stored selector."""
        try:
            el = await context.query_selector(detected.element_selector)
            if el:
                return el
        except Exception:
            pass

        # Fallback: try by id, then name
        if detected.id_attr:
            try:
                el = await context.query_selector(f"#{detected.id_attr}")
                if el:
                    return el
            except Exception:
                pass

        if detected.name_attr:
            try:
                el = await context.query_selector(f"[name='{detected.name_attr}']")
                if el:
                    return el
            except Exception:
                pass

        return None

    async def _fill_text(
        self, element: ElementHandle, value: str, detected: DetectedField,
    ) -> bool:
        """Fill a text input or textarea."""
        try:
            # Clear existing value
            await element.click()
            await element.fill("")
            await asyncio.sleep(0.1)

            # Type the value character by character for better compatibility
            # with React/Angular controlled inputs
            await element.type(value, delay=20)
            logger.debug(f"Typed '{value}' into {detected.field_type.value}")
            return True
        except Exception as e:
            logger.warning(f"type() failed for {detected.field_type.value}, trying fill(): {e}")
            try:
                await element.fill(value)
                return True
            except Exception as e2:
                logger.error(f"fill() also failed for {detected.field_type.value}: {e2}")
                return False

    async def _fill_select(
        self, element: ElementHandle, value: str, detected: DetectedField,
    ) -> bool:
        """Fill a <select> dropdown by finding the best matching option."""
        try:
            # Get all option values and texts
            options = await element.query_selector_all("option")
            best_match = None
            best_score = 0

            for opt in options:
                opt_text = (await opt.inner_text()).strip().lower()
                opt_value = (await opt.get_attribute("value") or "").strip().lower()
                val_lower = value.lower()

                # Exact match gets highest score
                if val_lower == opt_text or val_lower == opt_value:
                    best_match = await opt.get_attribute("value") or opt_text
                    break

                # Partial match
                score = 0
                if val_lower in opt_text:
                    score = len(val_lower) / len(opt_text) if opt_text else 0
                elif opt_text in val_lower:
                    score = len(opt_text) / len(val_lower) if val_lower else 0

                if score > best_score:
                    best_score = score
                    best_match = await opt.get_attribute("value") or opt_text

            if best_match:
                await element.select_option(value=best_match)
                logger.debug(f"Selected '{best_match}' for {detected.field_type.value}")
                return True
            else:
                # Try selecting by the value string directly
                await element.select_option(label=value)
                return True

        except Exception as e:
            logger.warning(f"Select fill failed for {detected.field_type.value}: {e}")
            return False

    async def _fill_choice(
        self,
        context: Union[Page, Frame],
        element: ElementHandle,
        value: str,
        detected: DetectedField,
    ) -> bool:
        """Fill radio buttons or checkboxes — find the option matching the value and click it."""
        try:
            name = detected.name_attr
            if not name:
                # Try to get name from the element
                name = await element.get_attribute("name") or ""

            if name:
                # Find all radio/checkbox inputs with same name
                group = await context.query_selector_all(f"input[name='{name}']")
            else:
                group = [element]

            val_lower = value.lower()
            for radio in group:
                # Check the label associated with this radio
                radio_id = await radio.get_attribute("id")
                label_text = ""
                if radio_id:
                    label_el = await context.query_selector(f"label[for='{radio_id}']")
                    if label_el:
                        label_text = (await label_el.inner_text()).strip().lower()

                radio_value = (await radio.get_attribute("value") or "").lower()

                if val_lower in label_text or val_lower in radio_value:
                    await radio.click()
                    logger.debug(f"Clicked radio/checkbox '{label_text or radio_value}' for {detected.field_type.value}")
                    return True

            # Fallback: click first option for "Yes" type questions
            if val_lower in ("yes", "true") and group:
                await group[0].click()
                return True

            return False

        except Exception as e:
            logger.error(f"Choice fill failed for {detected.field_type.value}: {e}")
            return False

    async def _handle_file_upload(
        self,
        context: Union[Page, Frame],
        detected: DetectedField,
    ) -> bool:
        """
        Handle file upload fields.
        Maps the detected FieldType + label keywords to the right document
        from profile.documents, then uploads it via Playwright.
        """
        docs = self.profile.documents
        label_lower = detected.label_text.lower()

        # ── Resolve which document to upload ─────────────────────────────
        file_path: Optional[str] = None

        if detected.field_type == FieldType.RESUME_UPLOAD:
            file_path = docs.resume or self.profile.resume_path

        elif detected.field_type == FieldType.COVER_LETTER_UPLOAD:
            file_path = docs.cover_letter or self.profile.cover_letter_path or None

        else:
            # Generic file field — try to match by label keywords
            if any(k in label_lower for k in ["10th", "sslc", "matriculation", "class x", "10 th"]):
                file_path = docs.marksheet_10th
            elif any(k in label_lower for k in ["12th", "intermediate", "hsc", "class xii", "12 th"]):
                file_path = docs.marksheet_12th
            elif any(k in label_lower for k in ["degree", "graduation", "convocation"]):
                file_path = docs.degree_certificate
            elif any(k in label_lower for k in ["consolidated", "transcript", "all semester"]):
                file_path = docs.consolidated_marksheet
            elif any(k in label_lower for k in ["semester", "marksheet", "mark sheet", "transcript"]):
                file_path = docs.semester_marksheets or docs.consolidated_marksheet
            elif any(k in label_lower for k in ["aadhar", "aadhaar", "uid"]):
                file_path = docs.aadhar
            elif any(k in label_lower for k in ["pan", "pan card"]):
                file_path = docs.pan_card
            elif any(k in label_lower for k in ["passport"]):
                file_path = docs.passport
            elif any(k in label_lower for k in ["offer letter", "appointment"]):
                file_path = docs.offer_letter
            elif any(k in label_lower for k in ["experience certificate", "exp cert"]):
                file_path = docs.experience_certificate
            elif any(k in label_lower for k in ["relieving", "relieve"]):
                file_path = docs.relieving_letter
            elif any(k in label_lower for k in ["salary slip", "payslip", "payroll"]):
                file_path = docs.salary_slips
            elif any(k in label_lower for k in ["portfolio", "work sample"]):
                file_path = docs.portfolio
            else:
                # Unknown upload — fall back to resume as best guess
                file_path = docs.resume or self.profile.resume_path
                logger.warning(
                    f"Unknown upload field '{detected.label_text}' — "
                    f"using resume as fallback."
                )

        # ── Validate path ─────────────────────────────────────────────────
        if not file_path:
            logger.warning(
                f"No document configured for upload field: '{detected.label_text}' — skipping."
            )
            return False

        abs_path = Path(file_path).resolve()
        if not abs_path.exists():
            logger.error(
                f"Document file not found: {abs_path} "
                f"(for field: '{detected.label_text}')"
            )
            return False

        logger.info(f"📎 Uploading '{abs_path.name}' for field '{detected.label_text}'")

        # ── Upload via direct input[type=file] ────────────────────────────
        try:
            element = await self._find_element(context, detected)
            if element:
                await element.set_input_files(str(abs_path))
                logger.info(f"✅ Uploaded via set_input_files: {abs_path.name}")
                return True
        except Exception as e:
            logger.debug(f"set_input_files failed: {e} — trying file chooser")

        # ── Fallback: file chooser (for styled upload buttons) ────────────
        try:
            upload_trigger = await context.query_selector(
                "[class*='upload' i] button, [class*='upload' i] a, "
                "[class*='attach' i] button, "
                "button:has-text('Upload'), button:has-text('Attach'), "
                "button:has-text('Choose File'), button:has-text('Browse'), "
                "label:has-text('Upload'), label:has-text('Attach'), "
                f"label[for='{detected.id_attr}']" if detected.id_attr else
                "label:has-text('Upload')"
            )
            if upload_trigger:
                async with context.expect_file_chooser(timeout=5000) as fc_info:
                    await upload_trigger.click()
                    file_chooser = await fc_info.value
                    await file_chooser.set_files(str(abs_path))
                logger.info(f"✅ Uploaded via file chooser: {abs_path.name}")
                return True
        except Exception as e:
            logger.error(f"File chooser upload also failed: {e}")

        return False

