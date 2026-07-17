"""ATS form-filling recipes used by the Phase 6 apply automation.

These selectors are best-effort snapshots of common public ATS markup for
Greenhouse, Lever, Workday, and BambooHR. Verify and adjust them against a
real low-stakes posting from each ATS before relying on autonomous submission,
because vendors can change form structure without notice.
"""

from __future__ import annotations

from urllib.parse import urlparse


RECIPES: dict[str, dict] = {
    "greenhouse": {
        "domain_match": ["greenhouse.io", "boards.greenhouse.io"],
        "selectors": {
            "first_name": "#first_name, input[name='job_application[first_name]']",
            "last_name": "#last_name, input[name='job_application[last_name]']",
            "email": "#email, input[name='job_application[email]']",
            "phone": "#phone, input[name='job_application[phone]']",
            "address_line1": "input[name*='address' i], input[id*='address' i]",
            "address_line2": "input[name*='address2' i], input[name*='address_2' i], input[id*='address2' i], input[id*='address_2' i]",
            "city": "input[name*='city' i], input[id*='city' i]",
            "state": "input[name*='state' i], input[name*='province' i], input[id*='state' i]",
            "postal_code": "input[name*='zip' i], input[name*='postal' i], input[id*='zip' i], input[id*='postal' i]",
            "country": "input[name*='country' i], input[id*='country' i]",
            "linkedin": "#job_application_answers_attributes_0_text_value, input[name*='linkedin' i]",
            "github": "input[name*='github' i]",
            "portfolio": "input[name*='portfolio' i], input[name*='website' i]",
            "resume_upload": "input[type=file]#resume, input[type=file][name='job_application[resume]']",
            "cover_letter_upload": "input[type=file]#cover_letter, input[type=file][name='job_application[cover_letter]']",
            "cover_letter_text": "textarea[name*='cover_letter' i], textarea[id*='cover_letter' i]",
            "submit": "input[type=submit], button[type=submit]",
        },
    },
    "lever": {
        "domain_match": ["jobs.lever.co"],
        "selectors": {
            "full_name": "input[name='name']",
            "first_name": "input[name='name'], input[name='first_name']",
            "last_name": "input[name='last_name']",
            "email": "input[name='email']",
            "phone": "input[name='phone']",
            "address_line1": "input[name*='address' i]",
            "address_line2": "input[name*='address2' i], input[name*='address_2' i]",
            "city": "input[name*='city' i]",
            "state": "input[name*='state' i], input[name*='province' i]",
            "postal_code": "input[name*='zip' i], input[name*='postal' i]",
            "country": "input[name*='country' i]",
            "linkedin": "input[name='urls[LinkedIn]'], input[name*='linkedin' i]",
            "github": "input[name='urls[GitHub]'], input[name*='github' i]",
            "portfolio": "input[name='urls[Portfolio]'], input[name*='portfolio' i], input[name*='website' i]",
            "resume_upload": "input[type=file][name='resume'], input[type=file]",
            "cover_letter_upload": "input[type=file][name='coverLetter']",
            "cover_letter_text": "textarea[name='comments'], textarea[name*='cover' i]",
            "submit": "button[type=submit], input[type=submit]",
        },
    },
    "workday": {
        "domain_match": ["myworkdayjobs.com"],
        "selectors": {
            "first_name": "input[data-automation-id='legalNameSection_firstName'], input[aria-label*='First Name' i]",
            "last_name": "input[data-automation-id='legalNameSection_lastName'], input[aria-label*='Last Name' i]",
            "email": "input[data-automation-id='email'], input[type='email']",
            "phone": "input[data-automation-id='phone-number'], input[type='tel']",
            "address_line1": "input[data-automation-id*='address' i], input[aria-label*='Address' i]",
            "address_line2": "input[data-automation-id*='address2' i], input[aria-label*='Address Line 2' i]",
            "city": "input[data-automation-id*='city' i], input[aria-label*='City' i]",
            "state": "input[data-automation-id*='state' i], input[aria-label*='State' i], input[aria-label*='Province' i]",
            "postal_code": "input[data-automation-id*='postal' i], input[aria-label*='Postal' i], input[aria-label*='Zip' i]",
            "country": "input[data-automation-id*='country' i], input[aria-label*='Country' i]",
            "linkedin": "input[aria-label*='LinkedIn' i]",
            "github": "input[aria-label*='GitHub' i]",
            "portfolio": "input[aria-label*='Website' i], input[aria-label*='Portfolio' i]",
            "resume_upload": "input[type=file]",
            "cover_letter_upload": "input[type=file][aria-label*='Cover Letter' i]",
            "cover_letter_text": "textarea[aria-label*='Cover Letter' i], textarea",
            "submit": "button[data-automation-id='bottom-navigation-next-button'], button[type=submit]",
        },
    },
    "bamboohr": {
        "domain_match": ["bamboohr.com"],
        "selectors": {
            "first_name": "input[name='firstName'], input[id*='first' i]",
            "last_name": "input[name='lastName'], input[id*='last' i]",
            "email": "input[name='email'], input[type='email']",
            "phone": "input[name='phone'], input[type='tel']",
            "address_line1": "input[name*='address' i], input[id*='address' i]",
            "address_line2": "input[name*='address2' i], input[name*='address_2' i], input[id*='address2' i], input[id*='address_2' i]",
            "city": "input[name*='city' i], input[id*='city' i]",
            "state": "input[name*='state' i], input[name*='province' i], input[id*='state' i]",
            "postal_code": "input[name*='zip' i], input[name*='postal' i], input[id*='zip' i], input[id*='postal' i]",
            "country": "input[name*='country' i], input[id*='country' i]",
            "linkedin": "input[name*='linkedin' i]",
            "github": "input[name*='github' i]",
            "portfolio": "input[name*='portfolio' i], input[name*='website' i]",
            "resume_upload": "input[type=file][name*='resume' i], input[type=file]",
            "cover_letter_upload": "input[type=file][name*='cover' i]",
            "cover_letter_text": "textarea[name*='cover' i], textarea",
            "submit": "button[type=submit], input[type=submit]",
        },
    },
}


def detect_recipe(url: str) -> dict | None:
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    for recipe in RECIPES.values():
        for domain in recipe["domain_match"]:
            normalized = domain.lower()
            if host == normalized or host.endswith(f".{normalized}"):
                return recipe
    return None


def generic_fallback_selectors() -> dict:
    return {
        "first_name": r"first\s*name|given\s*name",
        "last_name": r"last\s*name|family\s*name|surname",
        "full_name": r"full\s*name|name",
        "email": r"e-?mail|email\s*address",
        "phone": r"phone|mobile|telephone",
        "address_line1": r"address|street",
        "address_line2": r"address\s*(line)?\s*2|apartment|suite|unit",
        "city": r"city|town",
        "state": r"state|province|region",
        "postal_code": r"postal|zip|post\s*code",
        "country": r"country",
        "linkedin": r"linkedin",
        "github": r"github",
        "portfolio": r"portfolio|website|personal\s*site",
        "cover_letter": r"cover\s*letter|message|additional\s*information",
        "resume_upload": r"resume|cv|curriculum\s*vitae",
    }
