import html
import re
import urllib.parse


def log(msg):
    print(f"[PARSER] {msg}")


CSC_APPEAL_TYPE_MARKERS = {
    "major_discipline": [
        "major discipline",
        "final notice of disciplinary action",
        "preliminary notice of disciplinary action",
        "disciplinary removal",
        "removed from employment",
        "removal, effective",
        "termination from employment",
        "suspension of more than five working days",
        "fine for more than five working days"
    ],
    "minor_discipline": [
        "minor discipline",
        "written reprimand",
        "suspension of five working days or less",
        "fine of five working days or less"
    ],
    "grievance": [
        "grievance"
    ],
    "political_coercion_retaliation": [
        "political coercion",
        "retaliation",
        "retaliatory"
    ],
    "title_reallocation": [
        "title reallocation",
        "reallocation of",
        "title series",
        "job title",
        "reallocation request"
    ],
    "noncompetitive_allocation": [
        "allocation to noncompetitive division",
        "allocation to the noncompetitive division",
        "noncompetitive title",
        "allocated to the noncompetitive division",
        "allocation of the title",
        "allocate the title"
    ],
    "job_reevaluation": [
        "job reevaluation",
        "reevaluation request"
    ],
    "overtime_position_designation": [
        "overtime position designation",
        "position designation appeal"
    ],
    "overtime_title_designation": [
        "overtime title designation",
        "title designation appeal"
    ],
    "exam_eligibility": [
        "examination eligibility",
        "exam eligibility",
        "eligible to sit",
        "admission to the examination"
    ],
    "exam_makeup": [
        "make-up examination",
        "makeup examination",
        "make-up exam",
        "makeup exam"
    ],
    "exam_administration": [
        "examination administration",
        "exam administration",
        "administration of the examination"
    ],
    "exam_scoring": [
        "examination scoring",
        "exam scoring",
        "score appeal",
        "scoring appeal",
        "examination appeal",
        "examination appeals"
    ],
    "list_removal": [
        "list removal",
        "list removal appeal",
        "removed from the eligible list",
        "removal from the eligible list",
        "removal of his name",
        "removal of her name",
        "removal of their name",
        "request to remove"
    ],
    "medical_psychological_disqualification": [
        "medical disqualification",
        "psychological disqualification",
        "medically disqualified",
        "psychologically disqualified"
    ],
    "working_test_period": [
        "release at the end of the working test period",
        "separation at the end of the working test period",
        "working test period appeal",
        "extension of the working test period",
        "extend the working test period",
        "return to previously held permanent title at the end of the working test period"
    ],
    "sick_leave_injury": [
        "sick leave injury",
        "sli"
    ],
    "scor": [
        "supplemental compensation on retirement",
        "scor"
    ],
    "par": [
        "performance assessment review",
        "par rating",
        "par appeal"
    ],
    "discrimination": [
        "discrimination",
        "discrimination appeal",
        "reasonable accommodation",
        "disability discrimination",
        "race discrimination",
        "gender discrimination",
        "age discrimination"
    ],
    "layoff_rights": [
        "layoff rights",
        "layoff rights appeal",
        "special reemployment list",
        "reemployment rights"
    ],
    "good_faith_layoff": [
        "good faith layoff",
        "good faith layoff appeal",
        "good faith of a layoff"
    ],
    "salary_disapproval": [
        "salary disapproval",
        "salary adjustment disapproval"
    ],
    "request_for_reconsideration": [
        "request for reconsideration"
    ],
    "administrative_appeal": [
        "administrative appeal",
        "request for interim relief",
        "requests for interim relief",
        "request for interlocutory review"
    ],
    "oal_referral": [
        "transmit the matter to the office of administrative law",
        "referred to the office of administrative law",
        "referred to oal"
    ],
    "other": []
}


PUBLIC_ENTITY_MARKERS = [
    "county",
    "city of",
    "township",
    "borough",
    "village",
    "town of",
    "department",
    "office of",
    "commission",
    "authority",
    "board of education",
    "school district",
    "library",
    "redevelopment agency",
    "fire and rescue",
    "fire district",
    "correction center",
    "sheriff",
    "prosecutor",
    "state police",
    "juvenile justice",
    "youth justice",
    "motor vehicle",
    "court",
    "vicinage",
    "judiciary",
    "prison",
    "hospital",
    "board of social services",
    "police department",
    "fire department",
    "sheriff's office",
    "sheriffs office",
]


def normalize_text(text):
    log("Normalizing text")

    if not text:
        return ""

    text = html.unescape(text)

    text = re.sub(r'\b[d]{3,}\b', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'\b[x]{3,}\b', ' ', text, flags=re.IGNORECASE)

    text = re.sub(r'[^\w\s\.,;:\-\(\)/&\'"§]', ' ', text)
    text = re.sub(r'(\w)-\s+(\w)', r'\1\2', text)
    text = re.sub(r'\s+', ' ', text)

    return text.strip()


def extract_name_from_url(url):
    if not url:
        return "Unknown Case"

    filename = urllib.parse.unquote(url.split("/")[-1])
    filename = html.unescape(filename)
    filename = filename.replace(".pdf", "")

    filename = re.sub(r'^[AB]-?\d{1,4}\s*', '', filename, flags=re.IGNORECASE)
    filename = re.sub(r'^\d{1,2}-\d{1,2}-\d{2,4}\s*', '', filename)

    filename = re.sub(
        r'\b(LRD|LRG|SCD|DR|MISD|ENFD|ENFG|DISD|CLASS|CLA|WTP|BP|REC|RECON|AA)\b',
        '',
        filename,
        flags=re.IGNORECASE
    )

    filename = re.sub(r'\s+', ' ', filename)
    filename = filename.strip(" -_")

    return filename.title() if filename else "Unknown Case"


def extract_file_code(url):
    if not url:
        return ""

    filename = urllib.parse.unquote(url.split("/")[-1])
    filename = html.unescape(filename)

    m = re.search(r'\b([AB]-?\d{1,4})\b', filename, re.IGNORECASE)
    if m:
        return m.group(1).upper().replace("--", "-")

    return ""


def normalize_person_name(name):
    if not name:
        return ""

    cleaned = html.unescape(name)
    cleaned = cleaned.replace("\xa0", " ")
    cleaned = cleaned.replace("’", "'")
    cleaned = cleaned.replace("‘", "'")
    cleaned = cleaned.replace("–", "-")
    cleaned = cleaned.replace("—", "-")
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(" ,;:-")

    cleaned = re.sub(r'^\s*members?\s+', '', cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(
        r',\s*(?:acting\s+)?chair(?:person|woman)?(?:\s*/\s*chief\s+executive\s+officer|\s*&\s*chief\s+executive\s+officer|\s*/\s*ceo|\s+ceo)?$',
        '',
        cleaned,
        flags=re.IGNORECASE
    )
    cleaned = re.sub(
        r',\s*chair(?:person|woman)?$',
        '',
        cleaned,
        flags=re.IGNORECASE
    )
    cleaned = re.sub(r'\s+', ' ', cleaned).strip(" ,;:-")

    return cleaned


def normalize_person_name_key(name):
    cleaned = normalize_person_name(name)

    if not cleaned:
        return ""

    tokens = re.findall(r"[A-Za-z]+", cleaned)
    tokens = [
        token.lower()
        for token in tokens
        if len(token) > 1
    ]

    return " ".join(tokens)


def normalize_meeting_item_key(code):
    if not code:
        return ""

    cleaned = html.unescape(code)
    cleaned = cleaned.upper()
    cleaned = cleaned.replace("–", "-").replace("—", "-")
    cleaned = re.sub(r'\s+', '', cleaned)

    m = re.match(r'^([AB])-?0*(\d+)$', cleaned)

    if m:
        return f"{m.group(1)}{int(m.group(2))}"

    cleaned = cleaned.strip("-_ ")
    cleaned = re.sub(r'[^A-Z0-9]+', '_', cleaned).strip("_")

    return cleaned


def format_minutes_item_code(code):
    key = normalize_meeting_item_key(code)
    m = re.match(r'^([AB])(\d+)$', key)

    if not m:
        return key

    return f"{m.group(1)}-{int(m.group(2))}"


def expand_meeting_item_variants(code):
    key = normalize_meeting_item_key(code)
    m = re.match(r'^([AB])(\d+)$', key)

    if not m:
        return {key} if key else set()

    letter = m.group(1)
    number = int(m.group(2))

    return {
        f"{letter}{number}",
        f"{letter}{number:03d}",
        f"{letter}-{number}",
        f"{letter}-{number:03d}"
    }


def clean_header_title(raw):
    if not raw:
        return ""

    title = raw.strip()
    title = re.sub(r'\s+', ' ', title)
    title = re.sub(r',?\s*[:;]\s*OF THE\s+', ', ', title, flags=re.IGNORECASE)
    title = re.sub(r'\bf\s+OF THE\s+', ' ', title, flags=re.IGNORECASE)
    title = title.strip(" ,:;-")

    title = re.sub(
        r'^(In the Matter of\s+)(?:the\s+)?appeals?\s+of\s+',
        r'\1',
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r'^(In the Matter of\s+)(?:the\s+)?appeal\s+of\s+',
        r'\1',
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r'^(?:the\s+)?appeals?\s+of\s+',
        '',
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r'^(?:the\s+)?appeal\s+of\s+',
        '',
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r'^(?:the\s+)?request\s+of\s+',
        '',
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r'^(?:the\s+)?request\s+by\s+',
        '',
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r'^(?:the\s+)?petition\s+of\s+',
        '',
        title,
        flags=re.IGNORECASE
    )

    title = re.sub(
        r'(,\s+(?:a|an)\s+[A-Za-z0-9/\-\s]+?)\s+with\s+.*$',
        r'\1',
        title,
        flags=re.IGNORECASE
    )

    cut_patterns = [
        r',\s+represented\s+by.*$',
        r',\s+a\s+former.*$',
        r',\s+an\s+employee.*$',
        r'\s+appeals.*$',
        r'\s+request[s]?\s+.*$',
        r'\s+challenge[s]?\s+.*$',
        r'\s+challenging\s+.*$'
    ]

    for pattern in cut_patterns:
        title = re.sub(pattern, '', title, flags=re.IGNORECASE).strip(" ,:;-")

    suffix_patterns = [
        r'^(In the Matter(?:s)? of\s+.+?)\s*,?\s*[:;]\s+(.+)$',
        r'^(In the Matter(?:s)? of\s+.+?)\s*,\s+(.+)$'
    ]

    for pattern in suffix_patterns:
        m = re.match(pattern, title, re.IGNORECASE)

        if not m:
            continue

        suffix = m.group(2).strip(" ,:;-")

        if re.match(r'^(?:a|an)\s+', suffix, re.IGNORECASE):
            continue

        if has_public_entity_marker(suffix):
            title = m.group(1).strip(" ,:;-")
            break

    title = re.sub(r'\s+\.', '.', title)
    title = re.sub(r'\s+,', ',', title)

    return title

def extract_the_appeals_of_title(head):
    patterns = [
        r'ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+The\s+appeals\s+of\s+(.*?)(?:,\s+former|\s+with\s+|,\s+with\s+|,\s+of\s+)',
        r'ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+The\s+appeal\s+of\s+(.*?)(?:,\s+former|\s+with\s+|,\s+with\s+|,\s+of\s+)',
        r'ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+The\s+appeals\s+of\s+(.*?)(?:\s+appeal|\s+appeals|\s+request|\s+requests)'
    ]

    for pattern in patterns:
        m = re.search(pattern, head, re.IGNORECASE)

        if not m:
            continue

        title_part = clean_header_title(m.group(1))

        if 2 <= len(title_part) <= 180:
            title = f"In the Matter of {title_part}"
            title = clean_header_title(title)
            log(f"The-appeals-of title extracted: {title}")
            return title

    return None

def extract_case_title(text, url=None):
    log("Extracting case title")

    if not text:
        if url:
            fallback = extract_name_from_url(url)
            return f"In the Matter of {fallback}"
        return "Unknown Title"

    title_text = re.sub(r'\s+', ' ', text)
    head = title_text[:5000]
    
    the_appeals_title = extract_the_appeals_of_title(head)

    if the_appeals_title:
        return the_appeals_title
    
    matter_patterns = [
        r'(In the Matter(?:s)? of\s+.+?)(?=\s+CSC\s+Docket|\s+CSC\s+DKT|\s+OAL\s+Docket|\s+FINAL\s+ADMINISTRATIVE\s+ACTION|\s+DECISION\s+OF\s+THE|\s+CIVIL\s+SERVICE\s+COMMISSION|\s+ISSUED:|$)',
        r'(In the Matter(?:s)? of\s+.+?)(?=\s+v\.|\s+CSC\s+|\s+OAL\s+|\s+ISSUED\s*:|$)'
    ]

    for pattern in matter_patterns:
        m = re.search(pattern, head, re.IGNORECASE)

        if m:
            title = clean_header_title(m.group(1))

            bad_fragments = [
                "decision of the",
                "civil service commission",
                "issued",
                "csc docket",
                "oal docket",
                "final administrative action"
            ]

            if not any(bad in title.lower() for bad in bad_fragments):
                if 12 <= len(title) <= 220:
                    log(f"Title extracted: {title}")
                    return title

    exam_title = re.search(
        r'ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+(.*?)\s+appeal(?:s)?\s+the\s+promotional\s+examination',
        head,
        re.IGNORECASE
    )

    if exam_title:
        title_part = clean_header_title(exam_title.group(1))
        if 2 <= len(title_part) <= 180:
            title = f"In the Matter of {title_part}"
            log(f"Examination header-derived title extracted: {title}")
            return title

    header_patterns = [
        r'(?:List Removal Appeal\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+appeals)',
        r'(?:Examination Appeals?\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+appeal|\s+appeals|\s+challenge|\s+challenging|\s+request)',
        r'(?:Discrimination Appeal\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+appeals)',
        r'(?:Layoff Rights Appeal\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+appeals|\s+requests|\s+request)',
        r'(?:Good Faith Layoff Appeal\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+appeals|\s+requests|\s+request)',
        r'(?:Request for Back Pay\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+requests|\s+request|\s+appeals)',
        r'(?:Request for Reconsideration(?:\s+Administrative Appeal)?\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:,\s+represented|\s+requests|\s+request|\s+appeals)',
        r'(?:Administrative Appeal\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+appeals|\s+requests)',
        r'(?:Title Reallocation\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+request|\s+requests|\s+appeals)',
        r'(?:Allocation to Noncompetitive Division\s+ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+request|\s+requests|\s+appeals)',
        r'(?:ISSUED:\s+[A-Za-z]+\s+\d{1,2},\s+\d{4}(?:\s+\([A-Z]+\))?\s+)(.*?)(?:\s+appeals|\s+requests|\s+request)'
    ]

    for pattern in header_patterns:
        m = re.search(pattern, head, re.IGNORECASE)

        if m:
            title_part = clean_header_title(m.group(1))

            if title_part.lower() in {"the", "the appeal", "the appeals"}:
                continue

            if 2 <= len(title_part) <= 180:
                title = f"In the Matter of {title_part}"
                title = clean_header_title(title)
                log(f"Header-derived title extracted: {title}")
                return title

    if url:
        fallback = extract_name_from_url(url)
        log(f"Fallback title from URL: {fallback}")
        return f"In the Matter of {fallback}"

    return "Unknown Title"


def extract_csc_docket_number(text):
    log("Extracting CSC docket number")

    patterns = [
        r'CSC\s+Docket\s+No\.?\s*([0-9]{4}\s*[-–]\s*[0-9]+)',
        r'CSC\s+Docket\s+Nos\.?\s*([0-9]{4}\s*[-–]\s*[0-9]+(?:\s*,\s*[0-9]{4}\s*[-–]\s*[0-9]+)*)',
        r'CSC\s+DKT\.?\s*No\.?\s*([0-9]{4}\s*[-–]\s*[0-9]+)',
        r'CSC\s+DKT\.?\s*([0-9]{4}\s*[-–]\s*[0-9]+)'
    ]

    for pattern in patterns:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            docket = re.sub(r'\s+', '', m.group(1)).replace("–", "-")
            log(f"CSC docket detected: {docket}")
            return docket

    return ""


def normalize_agency_name(agency_name):
    if not agency_name:
        return ""

    agency = agency_name.strip()
    agency = re.sub(r'\s+', ' ', agency)
    agency = agency.strip(" ,:;-")
    agency = re.sub(r'^(?:for\s+respondent|respondent)\s+', '', agency, flags=re.IGNORECASE)
    agency = re.sub(
        r'^County of\s+([A-Z][A-Za-z\s]+),\s+',
        r'\1 County ',
        agency,
        flags=re.IGNORECASE
    )
    agency = re.sub(
        r',\s+(?=(?:Police|Fire|Sheriff|Prosecutor|Department|Office|Commission|Authority|Board)\b)',
        ' ',
        agency
    )

    agency = re.sub(r'\s+CSC\s+Docket\s+Nos?.*$', '', agency, flags=re.IGNORECASE)
    agency = re.sub(r'\s+FINAL\s+ADMINISTRATIVE\s+ACTION.*$', '', agency, flags=re.IGNORECASE)
    agency = re.sub(r'^\bthe\s+(?=(city|township|borough|village|town|county|department)\b)', '', agency, flags=re.IGNORECASE)
    agency = re.sub(
        r'\s+is\s+(?:properly|correctly)\s+classified\s+as.*$',
        '',
        agency,
        flags=re.IGNORECASE
    )
    agency = re.sub(
        r'\s+is\s+classified\s+as.*$',
        '',
        agency,
        flags=re.IGNORECASE
    )
    if re.match(
        r'^(?:new jersey\s+department|department\s+of|city\s+of|township\s+of|borough\s+of|town\s+of|village\s+of|[a-z\s]+county)\b',
        agency,
        re.IGNORECASE
    ):
        agency = re.sub(r'\s+is\s+.*$', '', agency, flags=re.IGNORECASE)

    detailed_match = re.search(
        r',\s+a\s+.*?\s+with\s+(?:the\s+)?(.+)$',
        agency,
        re.IGNORECASE
    )
    if detailed_match:
        agency = detailed_match.group(1).strip(" ,:;-")

    agency = re.sub(
        r'^(?:he|she|they)\s+(?:was|were)\s+with\s+(?:the\s+)?',
        '',
        agency,
        flags=re.IGNORECASE
    )
    agency = re.sub(
        r'^(?:the\s+)?appellant\s+(?:was|is)\s+with\s+(?:the\s+)?',
        '',
        agency,
        flags=re.IGNORECASE
    )
    agency = re.sub(
        r'^(?:the\s+)?respondent\s+(?:was|is)\s+',
        '',
        agency,
        flags=re.IGNORECASE
    )
    agency = re.sub(
        r'^which\s+represents\s+members\s+of\s+the\s+',
        '',
        agency,
        flags=re.IGNORECASE
    )

    agency = re.sub(r'\bSheriff\s+s\b', "Sheriff's", agency, flags=re.IGNORECASE)
    agency = re.sub(r'\bSherrif\b', "Sheriff", agency, flags=re.IGNORECASE)
    agency = re.sub(r'\bProsecutor\s+s\b', "Prosecutor's", agency, flags=re.IGNORECASE)
    agency = re.sub(r'\bPolice\s+Departinent\b', "Police Department", agency, flags=re.IGNORECASE)
    agency = re.sub(r'\bSheriff\'?s?\s+3\s+Department\b', "Sheriff's Department", agency, flags=re.IGNORECASE)
    agency = re.sub(r'\bDepartment\s+of\s+Economic\s*$', "Department of Economic Development", agency, flags=re.IGNORECASE)
    agency = re.sub(r'\s+', ' ', agency).strip(" ,:;-")

    agency_aliases = {
        "east orange": "City of East Orange",
        "newark": "City of Newark",
        "jersey city": "City of Jersey City",
        "hoboken": "City of Hoboken",
        "trenton": "City of Trenton",
        "bayonne": "City of Bayonne",
        "camden": "City of Camden",
        "clifton": "City of Clifton",
        "hackensack": "City of Hackensack",
        "atlantic city": "City of Atlantic City",
        "new brunswick": "City of New Brunswick",
        "perth amboy": "City of Perth Amboy",
        "vineland": "City of Vineland",
        "mount laurel": "Township of Mount Laurel",
        "orange": "City of Orange Township",
        "sayreville": "Borough of Sayreville",
        "paterson": "City of Paterson",
        "elizabeth": "City of Elizabeth",
        "statewide": "Statewide",
        "various jurisdictions": "Various Jurisdictions",
        "various titles and jurisdictions": "Various Jurisdictions",
        "treasury": "Department of the Treasury",
        "department of treasury": "Department of the Treasury",
        "department of the treasury": "Department of the Treasury",
        "yjc": "Youth Justice Commission",
        "rahway": "City of Rahway",
        "plainfield": "City of Plainfield",
        "pompton lakes": "Borough of Pompton Lakes",
        "parsippany-troy hills": "Township of Parsippany-Troy Hills",
        "teaneck": "Township of Teaneck",
        "weehawken": "Weehawken Township",
        "west new york": "Town of West New York",
        "woodbridge": "Township of Woodbridge",
        "montclair": "Township of Montclair",
        "union": "Township of Union",          
        "wayne": "Township of Wayne",
        "passaic": "City of Passaic",
        "hillside": "Township of Hillside",
        "point pleasant borough": "Point Pleasant Borough",
        "hamilton township": "Hamilton Township",
        "office of information technology": "Office of Information Technology",
        "essex county": "Essex County",
        "bergen county": "Bergen County",
        "hudson county": "Hudson County",
        "middlesex county": "Middlesex County",
        "union county": "Union County",
        "camden county": "Camden County",
        "mercer county": "Mercer County",
        "ocean county": "Ocean County",
        "monmouth county": "Monmouth County",
        "sussex county": "Sussex County",
        "warren county": "Warren County",
        "hunterdon county": "Hunterdon County",
        "gloucester county": "Gloucester County",
        "cumberland county": "Cumberland County",
        "salem county": "Salem County",
        "pohatcong": "Pohatcong Township",
        "morris/sussex vicinage": "Superior Court of New Jersey, Morris/Sussex Vicinage",
        "rahway police department": "City of Rahway Police Department",
        "vineland police department": "City of Vineland Police Department",
        "pompton lakes police department": "Borough of Pompton Lakes Police Department",
        "lindenwold police department": "Borough of Lindenwold Police Department",
        "pohatcong police department": "Pohatcong Township Police Department",
        "atlantic city department of public safety and juvenile justice": "City of Atlantic City Department of Public Safety and Juvenile Justice",
        "county of bergen sheriff's department": "Bergen County Sheriff's Department",
        "cumberland county department of corrections": "Cumberland County Department of Corrections",
        "department of corrections": "Department of Corrections",
        "department of transportation": "Department of Transportation",
        "department of education": "Department of Education",
        "department of health": "Department of Health",
        "department of human services": "Department of Human Services",
        "department of children and families": "Department of Children and Families",
        "department of community affairs": "Department of Community Affairs",
        "department of labor": "Department of Labor",
        "department of environmental protection": "Department of Environmental Protection",
        "department of law and public safety": "Department of Law and Public Safety",
        "department of public safety": "Department of Public Safety",
        "department of public works": "Department of Public Works",
        "department of agriculture": "Department of Agriculture",
        "department of corrections and rehabilitation": "Department of Corrections and Rehabilitation",
        "department of military and veterans affairs": "Department of Military and Veterans Affairs",
        "elizabeth public library": "Elizabeth Public Library",
        "north hudson fire and rescue": "North Hudson Regional Fire and Rescue",
        "new jersey department of corrections": "Department of Corrections",
        "new jersey department of health": "Department of Health",
        "new jersey department of human services": "Department of Human Services",
        "new jersey department of law and public safety": "Department of Law and Public Safety",
        "department of the treasury": "Department of the Treasury",
        "department of the treasury division of taxation": "Department of the Treasury - Division of Taxation",
        "department of the treasury division of pensions and benefits": "Department of the Treasury - Division of Pensions and Benefits",
        "department of the treasury division of investment": "Department of the Treasury - Division of Investment",
        "department of the treasury division of revenue and enterprise services": "Department of the Treasury - Division of Revenue and Enterprise Services",
        "department of the treasury division of property management and construction": "Department of the Treasury - Division of Property Management and Construction",
        "department of the treasury division of administration": "Department of the Treasury - Division of Administration",
        "department of the treasury division of legal services": "Department of the Treasury - Division of Legal Services",
        "department of the treasury division of accounting and auditing": "Department of the Treasury - Division of Accounting and Auditing",
        "department of the treasury division of financial management": "Department of the Treasury - Division of Financial Management",
        "department of the treasury division of information technology": "Department of the Treasury - Division of Information Technology",
        "department of the treasury division of personnel": "Department of the Treasury - Division of Personnel",
        "department of the treasury division of communications": "Department of the Treasury - Division of Communications",
        "department of the treasury division of policy": "Department of the Treasury - Division of Policy",
        "department of the treasury division of strategic initiatives": "Department of the Treasury - Division of Strategic Initiatives",
        "department of the treasury division of public affairs": "Department of the Treasury - Division of Public Affairs",
        "department of the treasury division of legislative affairs": "Department of the Treasury - Division of Legislative Affairs",
        "department of the treasury division of public information": "Department of the Treasury - Division of Public Information"
        }
    

    department_match = re.match(
        r'^([A-Z][A-Za-z/\-\s]+?)\s+(Police Department|Fire Department)$',
        agency,
        re.IGNORECASE
    )

    if department_match:
        locality = department_match.group(1).strip(" ,:;-")
        department = department_match.group(2)
        locality_key = locality.lower()

        if locality_key in agency_aliases:
            return f"{agency_aliases[locality_key]} {department}"

    key = agency.lower()

    if key in agency_aliases:
        return agency_aliases[key]

    return agency


def has_public_entity_marker(value):
    if not value:
        return False

    lower_value = value.lower()

    return any(marker in lower_value for marker in PUBLIC_ENTITY_MARKERS)


def looks_like_jurisdiction_name(value):
    if not value:
        return False

    lowered = value.lower().strip()

    if lowered in {
        "various jurisdictions",
        "statewide",
        "state executive branch employees",
        "bilingual in spanish and english",
        "botany and pharmacy variants",
    }:
        return False

    if any(char.isdigit() for char in value):
        return False

    parts = re.split(r"[\s/\-]+", value.strip())
    parts = [part for part in parts if part]

    if len(parts) < 1 or len(parts) > 4:
        return False

    connector_words = {"and", "of", "the", "in"}

    for part in parts:
        if part.lower() in connector_words:
            continue

        if not re.match(r"^[A-Z][A-Za-z'.]+$", part):
            return False

    return True


def infer_agency_from_case_title(case_title):
    if not case_title:
        return ""

    body = re.sub(r'^\s*In the Matter(?:s)? of\s+', '', case_title, flags=re.IGNORECASE)

    scope_match = re.search(r'\((Statewide|Various Jurisdictions)\)', body, re.IGNORECASE)
    if scope_match:
        return normalize_agency_name(scope_match.group(1))

    if re.search(r'various\s+titles\s+and\s+jurisdictions', body, re.IGNORECASE):
        return "Various Jurisdictions"

    body = body.replace(";", ",")
    segments = [
        segment.strip(" ,:;-")
        for segment in body.split(",")
        if segment.strip(" ,:;-")
    ]

    for idx in range(len(segments) - 1, -1, -1):
        candidate = segments[idx]
        candidate_lower = candidate.lower()

        if candidate_lower in {
            "public utilities",
            "csc meeting dates 2025",
            "fy2025 compendium signature page",
        }:
            continue

        normalized = normalize_agency_name(candidate)

        if candidate_lower in {"statewide", "various jurisdictions"}:
            return normalized

        if has_public_entity_marker(normalized):
            return normalized

        if normalized != candidate:
            return normalized

        previous_segment = segments[idx - 1] if idx > 0 else ""
        previous_lower = previous_segment.lower()

        if looks_like_jurisdiction_name(normalized) and any([
            looks_like_person_name(previous_segment),
            re.search(r'\([A-Z]{1,3}\d{2,4}[A-Z]?\)', previous_segment or ""),
            any(marker in previous_lower for marker in [
                "officer",
                "sergeant",
                "captain",
                "lieutenant",
                "clerk",
                "scientist",
                "investigator",
                "director",
                "specialist",
                "assistant",
                "program",
                "trainee",
            ]),
        ]):
            return normalized

    return ""


def looks_like_person_name(value):
    if not value:
        return False

    if has_public_entity_marker(value):
        return False

    value = value.strip()

    if "," in value:
        return False

    parts = value.split()

    if len(parts) < 2 or len(parts) > 4:
        return False

    for part in parts:
        if not re.match(r"^[A-Z][A-Za-z'\.-]+$", part):
            return False

    return True


def is_bad_agency_capture(agency):
    if not agency:
        return True

    lower_agency = agency.lower().strip()

    bad_fragments = [
        "the county",
        "civil service commission",
        "decision of the",
        "issued",
        "the appeal",
        "initial decision",
        "final administrative action",
        "findings of fact",
        "conclusions of law",
        "effective",
        "notice date",
        "daily tasks",
        "routine duties",
        "requests a retroactive",
        "appeals the",
        "appeal of",
        "the appellant",
        "seven appointments",
        "these appointments",
        "their daily",
        "be approved",
        "higher salary increases",
        "it is noted",
        "announced open",
        "closing date",
        "period",
        "in accordance with n",
        "commission s september",
        "simultaneously exercising",
        "county and municipal personnel system",
        "correctional police sergeant",
        "correctional police officer with the county",
        "former county correctional officer",
        "former correctional officer",
        "former employee",
        "employee with the county",
        "department of policy",
        "obtained the assistance of",
        "was employed by",
        "following the",
        "he is the",
        "she is the",
        "see in the matter of",
        "for respondent",
        "ins sate zip",
        "bemait address"
    ]

    if any(bad in lower_agency for bad in bad_fragments):
        return True

    if re.match(r'^(a|an)\s+', lower_agency):
        return True

    if lower_agency.startswith("at the "):
        return True

    if lower_agency in {
        "it",
        "he",
        "she",
        "they",
        "county",
        "department",
        "new jersey department",
        "department of",
        "office",
        "or department",
    }:
        return True

    if looks_like_person_name(agency):
        return True

    if lower_agency.startswith("the ") and not re.match(
        r'^the\s+(city|township|borough|village|town|county|department|new jersey)\b',
        lower_agency
    ):
        return True

    if len(agency) > 120:
        return True

    if len(agency.split()) > 12:
        return True

    return False


def extract_agency_name(text):
    log("Extracting agency / appointing authority")

    if not text:
        return ""

    normalized = re.sub(r'\s+', ' ', text)
    head = normalized[:9000]

    patterns = [
        (r'for\s+respondent\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?County\s+Department\s+of\s+[A-Z][A-Za-z\s]+)\b', False),
        (r'for\s+respondent\s+(County\s+of\s+[A-Z][A-Za-z\s]+,\s+Department\s+of\s+[A-Z][A-Za-z\s]+)\b', False),
        (r'for\s+respondent\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?County\s+Sheriff\s*s\s+Department)\b', False),
        (r'for\s+respondent\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?County\s+Prosecutor\s*s\s+Office)\b', False),
        (r'for\s+respondent\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?(?:Department|Office|Commission|Authority|Township|Board of Education|School District))\b', False),
        (r'Respondent\.?\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?County\s+Department\s+of\s+[A-Z][A-Za-z\s]+)\b', False),
        (r'Respondent\.?\s+(County\s+of\s+[A-Z][A-Za-z\s]+,\s+Department\s+of\s+[A-Z][A-Za-z\s]+)\b', False),
        (r'Respondent\.?\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?County\s+Sheriff\s*s\s+Department)\b', False),
        (r'Respondent\.?\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?County\s+Prosecutor\s*s\s+Office)\b', False),
        (r'Respondent\.?\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?(?:Department|Office|Commission|Authority|Township|Board of Education|School District))\b', False),
       
        # Medical Review Panel / psychological disqualification candidate cases.
        (r'appeals\s+(?:his|her|their)\s+rejection\s+as\s+.*?\s+candidate\s+by\s+([A-Z][A-Za-z\s\.\'\-]+?)\s+and\s+its\s+request\s+to\s+remove', False),
        (r'appeals\s+(?:his|her|their)\s+rejection\s+as\s+.*?\s+candidate\s+by\s+([A-Z][A-Za-z\s\.\'\-]+?)\s+and\s+their\s+request\s+to\s+remove', False),
        (r'appeals\s+(?:his|her|their)\s+rejection\s+as\s+.*?\s+candidate\s+by\s+([A-Z][A-Za-z\s\.\'\-]+?)(?:,|\.)', False),

        (r'appeals\s+(?:his|her|their)\s+rejection\s+as\s+.*?\s+by\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?)(?:\s+and\s+its|\s+and\s+their|,|\.)', True),
        (r'from\s+the\s+eligible\s+list\s+for\s+.*?,\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?),\s+on\s+the\s+basis', True),
        (r'with\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?),\s+of\s+(?:his|her|their)\s+(?:removal|suspension|termination|discipline)', True),

        # Only accept represented-by captures when the captured text is clearly a public entity.
        (r'\([A-Z]+\)\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?),\s+represented\s+by', True),

        # Major discipline and other long-form appeals often identify the agency in the narrative.
        (r'The\s+appeal(?:s)?\s+of\s+.+?,\s+(?:an?\s+)?[A-Z][A-Za-z0-9/\-\s]+?\s+with\s+the\s+([A-Z][A-Za-z0-9&,\.\'\/\-\s]+?),\s+of\s+(?:his|her|their)', True),
        (r'The\s+appeal(?:s)?\s+of\s+.+?,\s+[A-Z][A-Za-z0-9/\-\s]+?,\s+([A-Z][A-Za-z0-9&,\.\'\/\-\s]+?),\s+(?:removal|suspension|demotion|termination)', True),
        (r'In the Matter(?:s)? of\s+.+?,\s*:?\s*(Superior Court of New Jersey,\s*[A-Z][A-Za-z/\s]+Vicinage)\s*:?', False),
        (r'In the Matter(?:s)? of\s+.+?,\s*:?\s*([A-Z][A-Za-z/\-\s]+?\s+Police\s+Department)\s*:?', False),
        (r'In the Matter(?:s)? of\s+.+?,\s*:?\s*([A-Z][A-Za-z/\-\s]+?\s+Fire\s+Department)\s*:?', False),
        (r'In the Matter(?:s)? of\s+.+?,\s*:?\s*([A-Z][A-Za-z/\-\s]+?\s+Sheriff\'?s?\s+Department)\s*:?', False),
        (r'In the Matter(?:s)? of\s+.+?,\s*:?\s*([A-Z][A-Za-z/\-\s]+?\s+Department\s+of\s+[A-Z][A-Za-z\s]+)\s*:?', False),
        (r'In the Matter(?:s)? of\s+.+?,\s*:?\s*([A-Z][A-Za-z/\-\s]+?\s+County\s+Corrections?\s+Center)\s*:?', False),
        (r'In the Matter(?:s)? of\s+.+?,\s*:?\s*([A-Z][A-Za-z/\-\s]+?\s+State\s+Prison)\s*:?', False),
        (r'In the Matter(?:s)? of\s+.+?,\s*:?\s*([A-Z][A-Za-z/\-\s]+?\s+Psychiatric\s+Hospital)\s*:?', False),

        # Header agency / jurisdiction captures for exam and classification decisions.
        (r'In the Matter(?:s)? of\s+.+?\([A-Z]{1,3}\d{2,4}[A-Z]?\),\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?)\s+CSC\s+Docket', False),
        (r'In the Matter(?:s)? of\s+.+?\((Statewide|Various Jurisdictions)\)\s+CSC\s+Docket', False),
        (r'In the Matter(?:s)? of\s+.+?,\s+((?:County\s+of\s+[A-Z][A-Za-z\s]+)|(?:Office\s+of\s+[A-Z][A-Za-z\s]+)|(?:[A-Z][A-Za-z\s]+Township)|(?:[A-Z][A-Za-z\s]+ Borough))\s+CSC\s+Docket', False),
        (r'In the Matter(?:s)? of\s+.+?,\s+(County\s+of\s+[A-Z][A-Za-z\s]+)\s+(?:CSC\s+Docket|:)', False),

        # Classification appeals often identify the appointing authority in the position narrative.
        (r'positions?\s+with\s+(?:the\s+)?([A-Z][A-Za-z0-9&,\.\'\-\s]+?)\s+(?:is|are)\s+properly\s+classified', False),
        (r'positions?\s+with\s+(?:the\s+)?([A-Z][A-Za-z0-9&,\.\'\-\s]+?)\s+(?:was|were)\s+properly\s+classified', False),
        (r'with\s+(?:the\s+)?(Office\s+of\s+[A-Z][A-Za-z\s]+)\s*(?:\([^)]*\))?,\s+represented\s+by', False),

        (r'with\s+(?:the\s+)?([A-Z][A-Za-z0-9&,\.\'\-\s]+?)\s+\([^)]*\),?\s+appeals', True),
        (r'with\s+(?:the\s+)?(Department\s+of\s+the\s+Treasury|Department\s+of\s+[A-Z][A-Za-z\s]+)', False),
#       (r'for\s+.*?\([A-Z0-9]+\),\s+([A-Z][A-Za-z0-9&,\.\'\-\s]+?)(?:\.|\))', True),

        (r'\b([A-Z][A-Za-z\s]+County,\s+[A-Z][A-Za-z\s]+Department)\b', False),
        (r'\b([A-Z][A-Za-z\s]+County,\s+[A-Z][A-Za-z\s]+Office)\b', False),
        (r'\b([A-Z][A-Za-z\s]+County\s+Department\s+of\s+[A-Z][A-Za-z\s]+)\b', False),
        (r'\b(County\s+of\s+[A-Z][A-Za-z\s]+,\s+Department\s+of\s+[A-Z][A-Za-z\s]+)\b', False),
        (r'\b(City\s+of\s+[A-Z][A-Za-z\s]+)', False),
        (r'\b(Township\s+of\s+[A-Z][A-Za-z\s]+)', False),
        (r'\b(Borough\s+of\s+[A-Z][A-Za-z\s]+)', False),
        (r'\b(Village\s+of\s+[A-Z][A-Za-z\s]+)', False),
        (r'\b(Town\s+of\s+[A-Z][A-Za-z\s]+)', False),
        (r'\b([A-Z][A-Za-z\s]+County,\s+Department\s+of\s+[A-Z][A-Za-z\s]+)', False),
        (r'\b([A-Z][A-Za-z\s]+County\s+Sheriff\s*s\s+Department)', False),
        (r'\b([A-Z][A-Za-z\s]+County\s+Sheriff\'?s\s+Department)', False),
        (r'\b([A-Z][A-Za-z\s]+County\s+Prosecutor\s*s\s+Office)', False),
        (r'\b([A-Z][A-Za-z\s]+County\s+Prosecutor\'?s\s+Office)', False),
        (r'\b([A-Z][A-Za-z\s]+County)\b', False),
        (r'\b(New Jersey\s+Department\s+of\s+[A-Z][A-Za-z\s]+)', False),
        (r'\b(Department\s+of\s+the\s+Treasury)', False),
        (r'\b(Department\s+of\s+[A-Z][A-Za-z\s]+)', False),
        (r'\b(Youth Justice Commission)', False),
        (r'\b(Juvenile Justice Commission)', False),
        (r'\b(Motor Vehicle Commission)', False),
        (r'\b([A-Z][A-Za-z\s]+Board\s+of\s+Education)', False),
        (r'\b([A-Z][A-Za-z\s]+School\s+District)', False)
    ]

    for pattern, require_public_marker in patterns:
        m = re.search(pattern, head, re.IGNORECASE)

        if not m:
            continue

        agency = m.group(1).strip()
        agency = re.sub(r'\s+', ' ', agency)
        agency = agency.strip(" ,:;-")
        agency = normalize_agency_name(agency)

        if require_public_marker and not has_public_entity_marker(agency):
            continue

        if is_bad_agency_capture(agency):
            continue

        log(f"Agency detected: {agency}")
        return agency

    return ""


def classify_agency_level(agency_name, text=""):
    if not agency_name:
        return "unknown"

    agency = agency_name.lower()

    if agency == "statewide":
        return "statewide"

    if agency == "various jurisdictions":
        return "multi_jurisdiction"

    if "county" in agency:
        return "county"

    municipal_markers = [
        "city of",
        "township",
        "borough",
        "village",
        "municipality of",
        "town of"
    ]

    if any(marker in agency for marker in municipal_markers):
        return "municipal"

    if any(marker in agency for marker in [
        "police department",
        "fire department",
    ]):
        return "municipal"

    authority_markers = [
        "authority",
        "parking authority",
        "housing authority",
        "utilities authority",
        "sewerage authority",
        "board of education",
        "school district",
        "library",
        "fire district"
    ]

    if any(marker in agency for marker in authority_markers):
        return "local_authority"

    state_markers = [
        "state of new jersey",
        "new jersey department",
        "department of children and families",
        "department of corrections",
        "department of human services",
        "department of health",
        "trenton psychiatric hospital",
        "department of environmental protection",
        "department of transportation",
        "department of law and public safety",
        "department of the treasury",
        "department of treasury",
        "treasury",
        "motor vehicle commission",
        "juvenile justice commission",
        "youth justice commission",
        "state police",
        "superior court of new jersey",
        "vicinage",
        "judiciary",
        "psychiatric hospital",
        "state prison"
    ]

    if any(marker in agency for marker in state_markers):
        return "state"

    return "unknown"

def extract_agency_metadata(text):
    agency_name = extract_agency_name(text)
    agency_level = classify_agency_level(agency_name, text)

    return {
        "agency_name": agency_name,
        "appointing_authority": agency_name,
        "agency_level": agency_level
    }


def extract_header_appeal_type(text):
    log("Extracting appeal type from CSC header")

    if not text:
        return None

    head = text[:4500].lower()

    header_map = [
        ("back_pay", [
            "request for back pay"
        ]),
        ("medical_psychological_disqualification", [
            "medical review panel appeal",
            "medical disqualification appeal",
            "psychological disqualification appeal",
            "psychological disqualification",
            "medical disqualification"
        ]),
        ("title_reallocation", [
            "title reallocation",
            "reallocation of"
        ]),
        ("noncompetitive_allocation", [
            "allocation to noncompetitive division",
            "allocation to the noncompetitive division",
            "title creation",
            "request for title creation",
            "title consolidation/title creation",
            "title consolidation",
            "noncompetitive title"
        ]),
        ("list_removal", [
            "list removal appeal"
        ]),
        ("exam_scoring", [
            "examination appeals",
            "examination appeal"
        ]),
        ("discrimination", [
            "discrimination appeal"
        ]),
        ("classification", [
            "classification appeal",
            "classification request",
            "reclassification appeal"
        ]),
        ("working_test_period", [
            "working test period appeal"
        ]),
        ("good_faith_layoff", [
            "good faith layoff appeal"
        ]),
        ("layoff_rights", [
            "layoff rights appeal"
        ]),
        ("salary_disapproval", [
            "salary disapproval"
        ]),
        ("par", [
            "performance assessment review appeal",
            "par appeal"
        ]),
        ("grievance", [
            "grievance appeal"
        ]),
        ("request_for_reconsideration", [
            "request for reconsideration"
        ]),
        ("administrative_appeal", [
            "administrative appeal",
            "request for interim relief",
            "requests for interim relief",
            "request for interlocutory review"
        ])
    ]

    for appeal_type, markers in header_map:
        if any(marker in head for marker in markers):
            log(f"Header appeal type detected: {appeal_type}")
            return appeal_type

    return None


def extract_appeal_type(text):
    log("Extracting CSC appeal type")

    header_type = extract_header_appeal_type(text)

    if header_type:
        return header_type

    t = text.lower()
    head = t[:12000]

    if (
        "request for interim relief" in head
        or "requests for interim relief" in head
        or "request for interlocutory review" in head
    ):
        log("Appeal type detected from interim/interlocutory header: administrative_appeal")
        return "administrative_appeal"

    if (
        "title creation" in head
        or "request for title creation" in head
        or "title consolidation/title creation" in head
        or (
            "noncompetitive title" in head
            and "agency services" in head
        )
        or (
            "reallocation of" in head
            and "noncompetitive division" in head
        )
    ):
        log("Appeal type detected from title-creation/reallocation header: noncompetitive_allocation")
        return "noncompetitive_allocation"

    if (
        "on charges" in head
        and "administrative law judge" in head
        and any(marker in head for marker in [
            " removal",
            " suspension",
            " demotion",
        ])
    ):
        log("Appeal type detected from discipline narrative: major_discipline")
        return "major_discipline"

    # Deliberately excludes back_pay from body fallback.
    # Generic body references to back pay appear in discipline and eligible-list matters.
    # Deliberately avoids bare "classification" as a fallback marker.
    priority = [
        "medical_psychological_disqualification",
        "list_removal",
        "exam_scoring",
        "exam_administration",
        "exam_makeup",
        "exam_eligibility",
        "major_discipline",
        "minor_discipline",
        "title_reallocation",
        "noncompetitive_allocation",
        "classification",
        "working_test_period",
        "discrimination",
        "request_for_reconsideration",
        "administrative_appeal",
        "job_reevaluation",
        "overtime_position_designation",
        "overtime_title_designation",
        "political_coercion_retaliation",
        "layoff_rights",
        "good_faith_layoff",
        "sick_leave_injury",
        "salary_disapproval",
        "scor",
        "par",
        "grievance",
        "oal_referral"
    ]

    for appeal_type in priority:
        markers = CSC_APPEAL_TYPE_MARKERS.get(appeal_type, [])
        if any(marker in t for marker in markers):
            log(f"Appeal type detected: {appeal_type}")
            return appeal_type

    log("Appeal type detected: other")
    return "other"


def classify_decision_type(text):
    appeal_type = extract_appeal_type(text)

    if appeal_type in {"classification", "title_reallocation", "noncompetitive_allocation"}:
        return "classification"

    if appeal_type == "list_removal":
        return "eligible_list"

    if appeal_type in {
        "exam_scoring",
        "exam_administration",
        "exam_makeup",
        "exam_eligibility"
    }:
        return "exam"

    if appeal_type in {
        "back_pay",
        "request_for_reconsideration",
        "administrative_appeal",
        "working_test_period",
        "major_discipline",
        "minor_discipline",
        "discrimination",
        "layoff_rights",
        "good_faith_layoff",
        "medical_psychological_disqualification",
        "oal_referral"
    }:
        return "appeal"

    t = text.lower()

    if "eligible list" in t or "list removal" in t or "list certification" in t:
        return "eligible_list"

    if "in the matter of" in t or "appeal" in t:
        return "appeal"

    return "other"


def add_if_markers(text_lower, issues, label, markers):
    if any(marker in text_lower for marker in markers):
        issues.append(label)


def extract_issues(text, appeal_type=None):
    log("Extracting issues")

    t = text.lower()
    issues = []

    appeal_type = appeal_type or extract_appeal_type(text)

    appeal_type_issue_map = {
        "major_discipline": "discipline",
        "minor_discipline": "discipline",
        "working_test_period": "working_test_period",
        "list_removal": "eligible_list",
        "medical_psychological_disqualification": "medical_psychological_disqualification",
        "exam_scoring": "exam",
        "exam_administration": "exam",
        "exam_makeup": "exam",
        "exam_eligibility": "exam",
        "classification": "classification",
        "title_reallocation": "classification",
        "noncompetitive_allocation": "classification",
        "discrimination": "discrimination",
        "back_pay": "back_pay",
        "layoff_rights": "layoff",
        "good_faith_layoff": "layoff",
        "request_for_reconsideration": "reconsideration",
        "administrative_appeal": "administrative_appeal",
    }

    mapped_issue = appeal_type_issue_map.get(appeal_type)
    if mapped_issue:
        issues.append(mapped_issue)

    if appeal_type == "working_test_period":
        add_if_markers(t, issues, "working_test_period", [
            "working test period",
            "wtp"
        ])

        add_if_markers(t, issues, "extension", [
            "extension request",
            "requested an extension",
            "request for an extension",
            "extension of the working test period",
            "extend the working test period"
        ])

    if appeal_type in {"major_discipline", "minor_discipline"}:
        add_if_markers(t, issues, "discipline", [
            "major discipline",
            "minor discipline",
            "disciplinary removal",
            "final notice of disciplinary action",
            "preliminary notice of disciplinary action",
            "suspension of more than five working days",
            "termination from employment"
        ])

    if appeal_type == "list_removal":
        add_if_markers(t, issues, "eligible_list", [
            "eligible list",
            "list removal",
            "list certification",
            "request to remove",
            "removal of his name",
            "removal of her name",
            "removal of their name"
        ])

    if appeal_type == "medical_psychological_disqualification":
        add_if_markers(t, issues, "medical_psychological_disqualification", [
            "medical disqualification",
            "psychological disqualification",
            "medically disqualified",
            "psychologically disqualified"
        ])

    if appeal_type in {"exam_scoring", "exam_administration", "exam_makeup", "exam_eligibility"}:
        add_if_markers(t, issues, "exam", [
            "examination appeal",
            "examination appeals",
            "examination scoring",
            "exam scoring",
            "examination administration",
            "promotional examination"
        ])

    if appeal_type in {"classification", "title_reallocation", "noncompetitive_allocation"}:
        add_if_markers(t, issues, "classification", [
            "classification",
            "reallocation",
            "job title",
            "title series",
            "class specification",
            "noncompetitive division"
        ])

    if appeal_type == "discrimination":
        add_if_markers(t, issues, "discrimination", [
            "discrimination appeal",
            "discrimination",
            "reasonable accommodation"
        ])

    if appeal_type == "back_pay":
        add_if_markers(t, issues, "back_pay", [
            "request for back pay",
            "back pay"
        ])

    if appeal_type in {"layoff_rights", "good_faith_layoff"}:
        add_if_markers(t, issues, "layoff", [
            "layoff",
            "layoff rights",
            "good faith layoff",
            "special reemployment list"
        ])

    add_if_markers(t, issues, "procedural_issue", [
        "procedural violation",
        "procedural defect",
        "due process",
        "failed to follow",
        "failure to follow",
        "lack of notice",
        "proper notice"
    ])

    add_if_markers(t, issues, "timeliness", [
        "untimely",
        "not timely",
        "filed late",
        "submitted after the deadline",
        "submitted after deadline",
        "time barred"
    ])

    issues = sorted(set(issues))
    log(f"Issues detected: {issues}")

    return ",".join(issues)


def extract_arguments(text, appeal_type=None):
    log("Extracting arguments")

    t = text.lower()
    args = []

    appeal_type = appeal_type or extract_appeal_type(text)

    if "arbitrary, capricious" in t or "arbitrary capricious" in t:
        args.append("arbitrary_capricious")

    if (
        "burden of proof" in t
        or "failed to meet" in t
        or "failed to demonstrate" in t
        or "has not sustained" in t
        or "has not met" in t
    ):
        args.append("burden_issue")

    if (
        "procedural violation" in t
        or "procedural defect" in t
        or "due process" in t
        or "failed to follow" in t
        or "failure to follow" in t
    ):
        args.append("procedural_failure")

    if "bad faith" in t or "pretext" in t or "retaliatory" in t or "retaliation" in t:
        args.append("bad_faith")

    if appeal_type == "working_test_period":
        if "working test period" in t or "performance during the working test period" in t:
            args.append("wtp_argument")

        if (
            "extension request" in t
            or "requested an extension" in t
            or "extension of the working test period" in t
            or "extend the working test period" in t
        ):
            args.append("extension_issue")

    if appeal_type == "list_removal":
        if (
            "failed to respond to the certification notice" in t
            or "removal from the eligible list" in t
            or "removed from the eligible list" in t
        ):
            args.append("eligible_list_argument")

    if appeal_type == "medical_psychological_disqualification":
        if "psychological disqualification" in t or "medical disqualification" in t:
            args.append("medical_psychological_argument")

    if appeal_type in {"exam_scoring", "exam_administration", "exam_makeup", "exam_eligibility"}:
        if "examination" in t or "scoring" in t or "score" in t:
            args.append("exam_argument")

    if appeal_type in {"classification", "title_reallocation", "noncompetitive_allocation"}:
        if "classification" in t or "reallocation" in t or "job title" in t or "title series" in t:
            args.append("classification_argument")

    if appeal_type == "discrimination":
        if "discrimination" in t or "reasonable accommodation" in t:
            args.append("discrimination_argument")

    if appeal_type == "back_pay":
        if "back pay" in t:
            args.append("back_pay_argument")

    if appeal_type in {"layoff_rights", "good_faith_layoff"}:
        if "layoff" in t:
            args.append("layoff_argument")

    args = sorted(set(args))
    log(f"Arguments detected: {args}")

    return ",".join(args)


def _clean_alj_recommendation(value):
    if not value:
        return ""

    cleaned = re.sub(r"\s+", " ", value)
    cleaned = cleaned.strip(" .,:;-")
    cleaned = re.sub(r"^(?:that\s+)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"^(?:the\s+commission\s+)?(?:should\s+)?", "", cleaned, flags=re.IGNORECASE)
    return cleaned[:240]


def extract_alj_recommendation(text):
    log("Extracting ALJ recommendation")

    if not text:
        return ""

    normalized = re.sub(r"\s+", " ", text)
    windows = [normalized[:25000], normalized[-12000:]]

    patterns = [
        r"Recommendation of the Administrative Law Judge\s*[-:]\s*([^\.]+)",
        r"recommendation to\s+([^\.]+)",
        r"Administrative Law Judge .*? recommended that\s+([^\.]+?)\.",
    ]

    for window in windows:
        for pattern in patterns:
            m = re.search(pattern, window, re.IGNORECASE)

            if not m:
                continue

            recommendation = _clean_alj_recommendation(m.group(1))

            if recommendation:
                log(f"ALJ recommendation detected: {recommendation}")
                return recommendation

    return ""


def infer_outcome_from_recommendation(recommendation):
    rec = (recommendation or "").strip().lower()

    if not rec:
        return ""

    modified_markers = [
        "modify the removal",
        "modify the demotion",
        "modify the suspension",
        "modify the penalty",
        "reduce the penalty",
        "reduce the suspension",
        "convert the removal",
    ]

    denied_markers = [
        "uphold the removal",
        "uphold the demotion",
        "uphold the suspension",
        "uphold the return to the previously held permanent title",
        "uphold the release at the end of the working test period",
        "deny the appeal",
        "deny the request",
        "dismiss the appeal",
        "find the action justified",
    ]

    granted_markers = [
        "reverse the removal",
        "reverse the demotion",
        "reverse the suspension",
        "reverse the charges",
        "grant the appeal",
        "grant the request",
        "grant the appellant",
        "granting the appellant s motion for summary decision",
        "granting the appellant's motion for summary decision",
        "permit the appellant to submit",
        "permit the petitioner to submit",
        "allow the appellant to submit",
        "allow the petitioner to submit",
        "name be added",
        "name be restored",
        "score be raised",
        "dismiss all charges",
        "reinstate",
    ]

    if any(marker in rec for marker in modified_markers):
        return "modified"

    if (
        ("reverse" in rec or "dismiss" in rec)
        and ("uphold" in rec or "suspension" in rec or "demotion" in rec)
    ):
        return "modified"

    if any(marker in rec for marker in denied_markers):
        return "denied"

    if any(marker in rec for marker in granted_markers):
        return "granted"

    if "remand" in rec:
        return "remanded"

    if "office of administrative law" in rec or "referred to oal" in rec:
        return "oal_referral"

    if "dismiss" in rec:
        return "dismissed"

    return ""


def extract_procedural_posture(text, appeal_type=None, source_kind=""):
    t = re.sub(r"\s+", " ", (text or "").lower())
    appeal_type = (appeal_type or "").strip().lower()
    source_kind = (source_kind or "").strip().lower()

    if source_kind == "chair":
        return "chair_decision"

    if (
        "administrative law judge" in t
        or "office of administrative law" in t
        or "referred to oal" in t
        or "initial decision" in t
    ):
        return "oal_contested_case"

    if (
        appeal_type in {"classification", "title_reallocation", "noncompetitive_allocation", "job_reevaluation"}
        and "agency services" in t
    ):
        return "agency_services_review"

    return "direct_commission_review"


def _detect_disposition_target(text, appeal_type=""):
    t = re.sub(r"\s+", " ", (text or "").lower())
    appeal_type = (appeal_type or "").strip().lower()

    if appeal_type in {"exam_scoring", "exam_administration", "exam_makeup", "exam_eligibility"}:
        if (
            "late application" in t
            or "submit an application" in t
            or "late examination application" in t
        ):
            return "late_application"
        if "score" in t or "scoring" in t or "rescore" in t:
            return "exam_score"
        return "exam_appeal"

    if appeal_type in {"classification", "title_reallocation", "noncompetitive_allocation", "job_reevaluation"}:
        return "classification"

    if appeal_type == "list_removal":
        return "eligible_list"

    if appeal_type == "back_pay":
        return "back_pay"

    if appeal_type in {"layoff_rights", "good_faith_layoff"}:
        return "layoff_rights"

    if appeal_type == "medical_psychological_disqualification":
        return "medical_disqualification"

    if appeal_type == "discrimination":
        if "reasonable accommodation" in t:
            return "accommodation"
        return "discrimination_claim"

    if appeal_type == "working_test_period":
        if (
            "release at the end of the working test period" in t
            or "return to the previously held permanent title" in t
            or "return to previously held permanent title" in t
        ):
            return "working_test_period_release"
        return "working_test_period"

    if appeal_type in {"major_discipline", "minor_discipline"}:
        if "removal" in t:
            return "removal"
        if "demotion" in t:
            return "demotion"
        if "suspension" in t:
            return "suspension"
        return "discipline"

    if "removal" in t:
        return "removal"
    if "demotion" in t:
        return "demotion"
    if "suspension" in t:
        return "suspension"
    if "eligible list" in t:
        return "eligible_list"
    if "classification" in t or "reallocation" in t or "job title" in t:
        return "classification"
    if "back pay" in t:
        return "back_pay"
    if "layoff" in t:
        return "layoff_rights"
    if "appeal" in t:
        return "appeal"
    if "request" in t or "petition" in t or "application" in t:
        return "request"

    return "other"


def _detect_disposition_reason(text, outcome=""):
    t = re.sub(r"\s+", " ", (text or "").lower())
    outcome = (outcome or "").strip().lower()

    if "failure to appear" in t or "failed to appear" in t:
        return "failure_to_appear"

    if (
        "untimely" in t
        or "not timely" in t
        or "filed late" in t
        or "submitted after the deadline" in t
        or "submitted after deadline" in t
        or "time barred" in t
    ):
        return "untimely"

    if "without prejudice" in t:
        return "without_prejudice"

    if "good cause to relax" in t:
        return "good_cause"

    if "settlement" in t or "settled" in t:
        return "settlement"

    if "moot" in t:
        return "mootness"

    if "lack of jurisdiction" in t or "no jurisdiction" in t:
        return "jurisdiction"

    if outcome == "dismissed":
        return "procedural_default"

    return ""


def _detect_remand_target(text):
    t = re.sub(r"\s+", " ", (text or "").lower())

    if "agency services" in t:
        return "agency_services"

    if "office of administrative law" in t or "referred to oal" in t or "transmit the matter to oal" in t:
        return "oal"

    if re.search(r"remand(?:ed)? to the appointing authority", t):
        return "appointing_authority"

    if re.search(r"remand(?:ed)? to the commission", t):
        return "commission"

    if re.search(r"remand(?:ed)? to the department", t):
        return "appointing_authority"

    return ""


def extract_disposition_details(text, appeal_type=None, outcome="", source_kind=""):
    resolved_outcome = (outcome or extract_outcome(text)).strip().lower()
    appeal_type = (appeal_type or "").strip().lower()

    kind_map = {
        "granted": "appeal_granted",
        "denied": "appeal_denied",
        "modified": "penalty_modified",
        "dismissed": "appeal_dismissed",
        "remanded": "matter_remanded",
        "oal_referral": "matter_referred_to_oal",
    }

    disposition_kind = kind_map.get(resolved_outcome, "")

    if disposition_kind == "appeal_granted":
        appellant_result = "favorable"
    elif disposition_kind == "appeal_denied":
        appellant_result = "unfavorable"
    elif disposition_kind == "penalty_modified":
        appellant_result = "mixed"
    elif disposition_kind in {"appeal_dismissed", "matter_remanded", "matter_referred_to_oal"}:
        appellant_result = "procedural"
    else:
        appellant_result = "unknown"

    return {
        "appellant_result": appellant_result,
        "disposition_kind": disposition_kind,
        "disposition_target": _detect_disposition_target(text, appeal_type=appeal_type),
        "disposition_reason": _detect_disposition_reason(text, outcome=resolved_outcome),
        "remand_target": _detect_remand_target(text),
        "procedural_posture": extract_procedural_posture(
            text,
            appeal_type=appeal_type,
            source_kind=source_kind,
        ),
    }


def format_appellant_result_label(appellant_result):
    labels = {
        "favorable": "Favorable to appellant",
        "unfavorable": "Unfavorable to appellant",
        "mixed": "Mixed or partially favorable",
        "procedural": "Procedural or interim action",
        "unknown": "Needs review",
    }
    return labels.get((appellant_result or "").strip().lower(), "Needs review")


def format_procedural_posture_label(procedural_posture):
    labels = {
        "chair_decision": "Chair-only decision",
        "oal_contested_case": "OAL contested case",
        "agency_services_review": "Agency Services review matter",
        "direct_commission_review": "Direct commission review",
    }
    return labels.get((procedural_posture or "").strip().lower(), "Unclassified posture")


def format_disposition_label(
    disposition_kind="",
    disposition_target="",
    disposition_reason="",
    remand_target="",
    outcome="",
):
    disposition_kind = (disposition_kind or "").strip().lower()
    disposition_target = (disposition_target or "").strip().lower()
    disposition_reason = (disposition_reason or "").strip().lower()
    remand_target = (remand_target or "").strip().lower()
    outcome = (outcome or "").strip().lower()

    if not disposition_kind:
        disposition_kind = {
            "granted": "appeal_granted",
            "denied": "appeal_denied",
            "modified": "penalty_modified",
            "dismissed": "appeal_dismissed",
            "remanded": "matter_remanded",
            "oal_referral": "matter_referred_to_oal",
        }.get(outcome, "")

    if disposition_kind == "appeal_granted":
        target_map = {
            "removal": "Appeal granted; removal reversed",
            "demotion": "Appeal granted; demotion reversed",
            "suspension": "Appeal granted; suspension reversed",
            "working_test_period_release": "Appeal granted; working-test-period release overturned",
            "exam_score": "Appeal granted; exam score adjusted",
            "late_application": "Appeal granted; late application accepted",
            "classification": "Appeal granted; classification relief ordered",
            "eligible_list": "Appeal granted; list status restored",
            "back_pay": "Appeal granted; back pay awarded",
            "layoff_rights": "Appeal granted; layoff rights relief ordered",
            "medical_disqualification": "Appeal granted; disqualification overturned",
            "discrimination_claim": "Appeal granted; discrimination relief ordered",
            "accommodation": "Appeal granted; accommodation relief ordered",
        }
        return target_map.get(disposition_target, "Appeal granted")

    if disposition_kind == "appeal_denied":
        target_map = {
            "removal": "Appeal denied; removal upheld",
            "demotion": "Appeal denied; demotion upheld",
            "suspension": "Appeal denied; suspension upheld",
            "working_test_period_release": "Appeal denied; working-test-period release upheld",
            "exam_score": "Appeal denied; score unchanged",
            "late_application": "Appeal denied; late application rejected",
            "classification": "Appeal denied; classification request rejected",
            "eligible_list": "Appeal denied; list status unchanged",
            "back_pay": "Appeal denied; back-pay request rejected",
            "layoff_rights": "Appeal denied; layoff challenge rejected",
            "medical_disqualification": "Appeal denied; disqualification upheld",
            "discrimination_claim": "Appeal denied; discrimination claim rejected",
            "accommodation": "Appeal denied; accommodation request rejected",
        }
        return target_map.get(disposition_target, "Appeal denied")

    if disposition_kind == "penalty_modified":
        target_map = {
            "removal": "Penalty modified; removal reduced",
            "demotion": "Penalty modified; demotion adjusted",
            "suspension": "Penalty modified; suspension adjusted",
            "discipline": "Penalty modified; discipline adjusted",
        }
        return target_map.get(disposition_target, "Relief modified in part")

    if disposition_kind == "appeal_dismissed":
        if disposition_reason == "failure_to_appear":
            return "Appeal dismissed for failure to appear"
        if disposition_reason == "untimely":
            return "Appeal dismissed as untimely"
        if disposition_reason == "without_prejudice":
            return "Appeal dismissed without prejudice"
        if disposition_reason == "jurisdiction":
            return "Appeal dismissed for lack of jurisdiction"
        return "Appeal dismissed on procedural grounds"

    if disposition_kind == "matter_remanded":
        target_map = {
            "agency_services": "Matter remanded to Agency Services",
            "appointing_authority": "Matter remanded to the appointing authority",
            "oal": "Matter remanded to OAL",
            "commission": "Matter remanded to the Commission",
        }
        return target_map.get(remand_target, "Matter remanded for further review")

    if disposition_kind == "matter_referred_to_oal":
        return "Matter referred to OAL for contested hearing"

    return "Needs manual disposition review"


def extract_outcome(text):
    log("Extracting outcome")

    t = re.sub(r'\s+', ' ', text.lower())
    head = t[:25000]
    tail = t[-12000:]
    alj_recommendation = extract_alj_recommendation(text)
    alj_outcome = infer_outcome_from_recommendation(alj_recommendation)

    search_spaces = []

    for window in [head, tail]:
        order_idx = window.rfind(" order ")
        search_spaces.append(window[order_idx:] if order_idx != -1 else window)

    search_spaces.extend([head, tail])

    ordered_regex_patterns = [
        ("granted", [
            r'the commission therefore reverses that action and grants',
            r'the action of the appointing authority .*? was not justified',
        ]),
        ("remanded", [
            r'it is ordered that agency services .*?(?:review|re-review) the classification',
            r'it is ordered that .*?(?:review|re-review) the classification of the position',
        ]),
        ("modified", [
            r'since the removal has been modified',
        ]),
        ("granted", [
            r'it is ordered that .*?score .*?(?:be raised|be increased)',
            r'it is ordered that .*?name be (?:added|restored) to .*?eligible list',
            r'it is ordered that .*?be rescored',
            r'it is ordered that .*?be permitted to submit an application',
            r'good cause to relax .*? allow .*? late application',
            r'good cause to relax .*? permit .*? submit .*? application',
            r'commission grants the appellant s appeal',
            r'commission grants the appeal of',
        ]),
        ("denied", [
            r'it is ordered that this appeal be denied',
            r'it is ordered that this request be denied',
            r'it is ordered that .*?score .*?remain unchanged',
            r'it is ordered that .*?position .*?properly classified as',
            r'the commission upholds the removal',
            r'the commission upholds the removals',
            r'the penalty of removal is appropriate and should be upheld',
            r'the action of the appointing authority in removing the appellants was justified',
            r'rejected .*? to reverse the removals',
            r'rejected .*? to reverse the removal',
            r'recommendation to uphold the removal',
            r'recommendation to uphold the suspension',
            r'recommendation to uphold the demotion',
            r'finds the penalty of removal is appropriate',
            r'clear that removal is the only appropriate penalty',
        ]),
    ]

    if alj_outcome and any(
        marker in head
        for marker in [
            "accepted and adopted the findings of fact and conclusions",
            "accepted the findings of fact and conclusions",
            "adopted the alj s findings of fact and conclusions of law",
            "adopted the alj s findings of fact and conclusions",
            "affirmed the recommendation of the administrative law judge",
            "adopted the recommendation of the administrative law judge",
            "accepted the findings of fact and conclusions of the alj as well as",
        ]
    ):
        log(f"Outcome inferred from adopted ALJ recommendation: {alj_outcome}")
        return alj_outcome

    for space in search_spaces:
        for outcome, patterns in ordered_regex_patterns:
            for pattern in patterns:
                if re.search(pattern, space):
                    log(f"Outcome detected from final section regex: {outcome}")
                    return outcome

    ordered_patterns = [
        ("remanded", [
            "be remanded",
            "is remanded",
            "are remanded",
            "remanded to the department",
            "remanded to the appointing authority",
            "agency services review the classification",
            "agency services re-review the classification",
            "review the classification of the position",
            "review the classification of the appellant s position",
            "re-review the classification of the appellant s position"
        ]),
        ("oal_referral", [
            "transmit the matter to the office of administrative law",
            "referred to the office of administrative law",
            "transmit the matter to oal",
            "referred to oal"
        ]),
        ("granted", [
            "be granted",
            "are granted",
            "appeal is granted",
            "request is granted",
            "petition is granted",
            "motion is granted",
            "granted the appeal",
            "commission grants the request",
            "commission grants the requests",
            "grants agency services request",
            "grants the request",
            "grants the requests",
            "be awarded",
            "awarded gross back pay",
            "awarded back pay",
            "be reallocated",
            "be allocated to the noncompetitive division",
            "be assigned to the noncompetitive division",
            "be established",
            "be created",
            "be admitted to the",
            "score be raised to",
            "score should be raised from",
            "score be increased from",
            "score for the technical component of the arriving scenario be raised",
            "score for the technical component of the incident command scenario be raised",
            "name be added to the",
            "name be restored to the",
            "eligible list with retroactive effect",
            "be rescored",
            "be given retroactive effect",
            "be permitted to submit an application",
            "be processed if eligible",
            "good cause to relax",
            "allow the appellant to submit a late application",
            "allow the petitioner to submit a late application",
            "permit the appellant to submit a late application",
            "permit the petitioner to submit a late application"
        ]),
        ("dismissed", [
            "be dismissed",
            "is dismissed",
            "are dismissed",
            "dismissed as untimely",
            "dismissed without prejudice"
        ]),
        ("denied", [
            "be denied",
            "are denied",
            "appeal is denied",
            "request is denied",
            "petition is denied",
            "motion is denied",
            "denied the appeal",
            "commission denies the request",
            "finds no basis to disturb",
            "remain unchanged",
            "remains unchanged",
            "properly classified as",
            "has not presented a sufficient basis",
            "has not demonstrated a sufficient basis",
            "has not established good cause",
            "fails to establish that",
            "no basis to warrant",
            "no basis to relax the scoring key",
            "generally denies requests to accept late examination applications",
            "the action of the appointing authority in removing the appellant was justified",
            "the action of the appointing authority in removing the appellants was justified",
            "upholds the removal",
            "upholds the removals",
            "the penalty of removal is appropriate and should be upheld",
            "finds the penalty of removal is appropriate"
        ]),
        ("modified", [
            "is modified",
            "penalty is modified",
            "penalty modified",
            "removal has been modified"
        ]),
        ("granted", [
            "is reversed",
            "decision is reversed",
            "removal is reversed",
            "reverses that action"
        ]),
        ("denied", [
            "is affirmed",
            "decision is affirmed",
            "removal is upheld",
            "termination is upheld",
            "should be upheld",
            "dismisses the appeal",
            "upholds that action and dismisses the appeal"
        ])
    ]

    for space in search_spaces:
        for outcome, markers in ordered_patterns:
            if any(marker in space for marker in markers):
                log(f"Outcome detected from final section: {outcome}")
                return outcome

    tail_markers = [
        ("oal_referral", [
            "matter be referred to the oal",
            "matters be transmitted to the office of administrative law",
            "matter be transmitted to the office of administrative law"
        ]),
        ("granted", [
            "be vacated",
            "charges are dismissed",
            "all therefore dismissed",
            "be reinstated"
        ]),
        ("granted", [
            "be restored to the eligible list",
            "be granted permanent status",
            "request for enforcement be granted",
            "back pay shall be awarded"
        ]),
        ("denied", [
            "name be removed from the subject eligible list",
            "name be removed from the eligible list"
        ])
    ]

    for outcome, markers in tail_markers:
        if any(marker in head for marker in markers) or any(marker in tail for marker in markers):
            log(f"Outcome detected from tail markers: {outcome}")
            return outcome

    if "granted" in head or "granted" in tail:
        return "granted"

    if "reversed" in head or "reversed" in tail:
        return "granted"

    if "modified" in head or "modified" in tail:
        return "modified"

    if "affirmed" in head or "affirmed" in tail or "upheld" in head or "upheld" in tail:
        return "denied"

    if "dismissed" in head or "dismissed" in tail:
        return "dismissed"

    if "denied" in head or "denied" in tail:
        return "denied"

    if "remand" in head or "remand" in tail:
        return "remanded"

    return "unknown"


def extract_vote(text):
    log("Extracting vote")

    t = text.lower()

    if "unanimous" in t:
        return "unanimous"

    if "dissent" in t or "dissenting" in t or "abstain" in t or "abstained" in t:
        return "split"

    if "majority" in t:
        return "split"

    patterns = [
        r'by\s+a\s+vote\s+of\s+(\d+)\s*[-–]\s*(\d+)',
        r'vote\s+was\s+(\d+)\s*[-–]\s*(\d+)',
        r'vote\s+of\s+(\d+)\s*[-–]\s*(\d+)',
        r'(\d+)\s+members?\s+in\s+favor.*?(\d+)\s+(?:members?\s+)?opposed'
    ]

    for pattern in patterns:
        m = re.search(pattern, t)
        if m:
            vote = f"{m.group(1)}-{m.group(2)}"
            log(f"Vote detected: {vote}")
            return vote

    return "unknown"


def extract_metadata(text, source_kind=""):
    log("Extracting metadata")

    agency_meta = extract_agency_metadata(text)
    appeal_type = extract_appeal_type(text)
    alj_recommendation = extract_alj_recommendation(text)
    outcome = extract_outcome(text)
    disposition = extract_disposition_details(
        text,
        appeal_type=appeal_type,
        outcome=outcome,
        source_kind=source_kind,
    )

    return {
        "csc_docket_number": extract_csc_docket_number(text),
        "issues": extract_issues(text, appeal_type=appeal_type),
        "arguments": extract_arguments(text, appeal_type=appeal_type),
        "alj_recommendation": alj_recommendation,
        "outcome": outcome,
        "vote": extract_vote(text),
        "appeal_type": appeal_type,
        **disposition,
        **agency_meta
    }
