"""Word lists that drive the radar.

Everything here is a heuristic you are expected to tune. The matcher reads a
domain right-to-left:

    guild  garage  group . com
    -----  ------  -----
    brand  trade   suffix

* SUFFIXES   - holding-company words a roll-up platform tends to use.
* FILLERS    - words allowed between the trade and the suffix
               ("unitedveterinary-care-group").
* TRADES     - fragmented local industries private equity rolls up, each with
               the spellings that show up in domain names.
* EXCLUDE    - real words that merely *end* in a trade token
               ("liverpool" is not a pool company).
"""

# Holding-company words. The first five are the ones the radar was built
# around; the rest are rarer but show up on platform names.
SUFFIXES = [
    "group", "partners", "holdings", "alliance", "brands",
    "collective", "companies", "holdco", "familyofbrands", "familyofcompanies",
]

# Any of these, rather than plain "group", is a stronger private-equity tell.
STRONG_SUFFIXES = {
    "partners", "holdings", "alliance", "brands", "collective",
    "companies", "holdco", "familyofbrands", "familyofcompanies",
}

# Words that may sit between the trade and the suffix.
FILLERS = [
    "services", "service", "solutions", "care", "pros", "experts",
    "specialists", "usa", "america",
]

# Legal tails sometimes glued onto the end of a domain.
LEGAL_TAILS = ["llc", "inc", "corp", "lp"]

# Canonical trade -> tokens as they appear in domains. Matching is
# longest-token-first, so "garagedoors" wins over "doors".
TRADES = {
    "HVAC": ["hvac", "heating", "cooling", "heatingandcooling", "heatingandair",
             "airconditioning", "comfort", "mechanical", "ductwork"],
    "Plumbing": ["plumbing", "plumbers", "plumber", "drain", "drains", "rooter",
                 "sewer", "waterheater", "waterheaters"],
    "Roofing": ["roofing", "roofers", "roof", "roofs", "exteriors", "siding"],
    "Garage Door": ["garage", "garages", "garagedoor", "garagedoors",
                    "overheaddoor", "overheaddoors"],
    "Windows & Doors": ["windows", "window", "doors", "glass"],
    "Electrical": ["electric", "electrical", "electricians", "electrician"],
    "Home Services": ["homeservices", "homeservice", "homepros", "handyman"],
    "Pest Control": ["pest", "pestcontrol", "termite", "exterminating",
                     "exterminators", "lawnandpest", "mosquito"],
    "Landscaping": ["landscape", "landscaping", "lawn", "lawncare", "turf",
                    "irrigation", "tree", "treecare", "arbor", "hardscape",
                    "hardscapes", "outdoorliving"],
    "Pool & Spa": ["pool", "pools", "poolservice", "poolandspa", "hottub"],
    "Fire & Life Safety": ["fireprotection", "firesafety", "sprinkler",
                           "sprinklers", "firelifesafety", "alarm", "alarms"],
    "Restoration": ["restoration", "waterdamage", "mitigation", "remediation",
                    "mold"],
    "Foundation & Waterproofing": ["foundationrepair", "waterproofing",
                                   "basement", "basements", "crawlspace"],
    "Painting": ["painting", "painters", "coatings"],
    "Flooring": ["flooring", "floors", "carpet", "carpets"],
    "Fencing": ["fence", "fencing", "fences"],
    "Septic": ["septic"],
    "Solar": ["solar"],
    "Cleaning": ["cleaning", "janitorial", "maids", "maid", "carpetcleaning"],
    "Moving": ["movers", "moving"],
    "Junk & Waste": ["junk", "junkremoval", "waste", "dumpster", "dumpsters",
                     "hauling", "disposal"],
    "Concrete & Paving": ["paving", "asphalt", "concrete", "masonry",
                          "sealcoating"],
    "Construction": ["construction", "builders", "builder", "building",
                     "contracting",
                     "contractors", "remodeling", "renovations",
                     "homeimprovement", "kitchenandbath", "cabinets",
                     "countertops"],
    # Not bare "auto": "<name>autogroup" is nearly always a car dealership.
    "Auto Repair": ["autorepair", "autocare", "collision", "autobody",
                    "bodyshop", "tire", "tires", "transmission"],
    "Car Wash": ["carwash", "carwashes", "autospa"],
    "Towing": ["towing", "tow"],
    "Veterinary": ["vet", "vets", "veterinary", "animalhospital",
                   "animalhealth", "petcare", "pethospital"],
    "Dental": ["dental", "dentistry", "dentists", "smile", "smiles",
               "orthodontics", "orthodontic", "ortho"],
    "Dermatology & Med Spa": ["dermatology", "derm", "medspa", "aesthetics"],
    "Eye Care": ["eyecare", "optometry", "vision", "ophthalmology", "eye"],
    "Therapy & Rehab": ["physicaltherapy", "therapy", "rehab", "physio", "aba",
                        "autism", "speechtherapy"],
    "Behavioral Health": ["behavioral", "behavioralhealth", "mentalhealth",
                          "psychiatry", "counseling"],
    "Home Health & Hospice": ["homehealth", "hospice", "homecare", "seniorcare",
                              "seniorliving", "assistedliving"],
    "Physician Practices": ["medical", "physicians", "pediatrics", "urology",
                            "cardiology", "orthopedics", "gastroenterology",
                            "oncology", "anesthesia", "radiology", "urgentcare",
                            "primarycare", "womenshealth", "fertility"],
    "Accounting & Tax": ["accounting", "cpa", "cpas", "tax", "bookkeeping"],
    "Wealth Management": ["wealth", "wealthmanagement", "financialadvisors"],
    "Insurance Agency": ["insurance", "insuranceagency"],
    "IT / MSP": ["managedit", "msp", "itsolutions"],
    "Funeral": ["funeral", "funeralhome", "funeralhomes", "cremation",
                "memorial"],
    "Childcare & Education": ["childcare", "daycare", "earlylearning",
                              "preschool", "montessori", "tutoring"],
    "Fitness": ["fitness", "gym", "gyms", "yoga", "pilates"],
    "Salon & Barber": ["salon", "salons", "barber", "barbers", "barbershop"],
    "Property Management": ["propertymanagement", "hoa",
                            "communitymanagement"],
    "Title & Escrow": ["title", "escrow"],
    "Elevator": ["elevator", "elevators"],
    "Water Treatment": ["watertreatment", "softwater", "waterconditioning"],
    "Signage": ["signs", "signage"],
    "Staffing": ["staffing"],
    "Storage & Marinas": ["selfstorage", "marina", "marinas"],
    "Laundry": ["laundromat", "laundry", "laundromats"],
    "Locksmith": ["locksmith", "locksmiths"],
    "Chimney": ["chimney"],
    "Appliance Repair": ["appliance", "appliances"],
    "Gutters & Insulation": ["gutter", "gutters", "insulation"],
}

# Real words that end in a trade token. If the text before the suffix ends in
# one of these, that token is not a trade hit.
EXCLUDE = [
    "liverpool", "blackpool", "whirlpool", "carpool", "cesspool", "genepool",
    "velvet", "budapest", "tempest", "proof", "harbor", "harbour",
    "hourglass", "lookingglass", "spyglass", "sunglass", "design", "designs",
    "accidental", "incidental", "occidental", "provision", "division",
    "television", "revision", "supervision", "envision", "outdoor",
    "outdoors", "indoor", "indoors", "mermaid", "mermaids", "subtitle",
    "commonwealth", "freemasonry", "antiseptic", "trumpets", "puppets",
    "subtree", "entitle", "discomfort", "teambuilding", "bodybuilding",
    "musclebuilding", "brandbuilding", "wealthbuilding", "audiencebuilding",
    "communitybuilding", "relationshipbuilding", "capacitybuilding", "worldbuilding",
]

# Brand words platform names lean on. A hit is a mild positive signal.
PLATFORM_WORDS = [
    "apex", "summit", "pinnacle", "legacy", "heritage", "guild", "united",
    "national", "american", "premier", "elevate", "ascend", "keystone",
    "cornerstone", "frontier", "catalyst", "horizon", "meridian", "anchor",
    "beacon", "crest", "sterling", "liberty", "patriot", "evergreen",
    "granite", "atlas", "titan", "vertex", "zenith", "northstar", "sentinel",
    "paragon", "vanguard", "bedrock", "trinity", "ironclad", "unified",
    "allied", "integrated", "family", "sila", "wrench", "rally", "relay",
]

# Place names in the brand usually mean a local operator, not a platform.
LOCAL_WORDS = [
    # states
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado",
    "connecticut", "delaware", "florida", "georgia", "hawaii", "idaho",
    "illinois", "indiana", "iowa", "kansas", "kentucky", "louisiana", "maine",
    "maryland", "massachusetts", "michigan", "minnesota", "mississippi",
    "missouri", "montana", "nebraska", "nevada", "newhampshire", "newjersey",
    "newmexico", "newyork", "northcarolina", "northdakota", "ohio",
    "oklahoma", "oregon", "pennsylvania", "rhodeisland", "southcarolina",
    "southdakota", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "westvirginia", "wisconsin", "wyoming",
    # large metros
    "atlanta", "austin", "baltimore", "boston", "charlotte", "chicago",
    "cincinnati", "cleveland", "columbus", "dallas", "denver", "detroit",
    "elpaso", "fortworth", "houston", "indianapolis", "jacksonville",
    "kansascity", "lasvegas", "losangeles", "louisville", "memphis", "miami",
    "milwaukee", "minneapolis", "nashville", "neworleans", "nyc", "oakland",
    "omaha", "orlando", "philadelphia", "philly", "phoenix", "pittsburgh",
    "portland", "raleigh", "richmond", "sacramento", "saltlake", "sanantonio",
    "sandiego", "sanfrancisco", "sanjose", "seattle", "stlouis", "tampa",
    "tucson", "tulsa", "dfw", "socal", "norcal",
]

# Registrars that mostly serve large corporations and brand-protection
# programmes. A small business rarely lands here.
CORPORATE_REGISTRARS = [
    "markmonitor", "csc corporate", "corporation service company", "com laude",
    "safenames", "lexsynergy", "brandsight", "nameshield", "ebrand",
    "101domain", "authentic web", "gandi corporate", "comlaude",
]

# Text that marks a WHOIS/RDAP registrant as hidden rather than real.
REDACTED_MARKERS = [
    "redacted", "privacy", "withheld", "proxy", "not disclosed", "data protected",
    "contact privacy", "domains by proxy", "whoisguard", "perfect privacy",
    "identity protect", "gdpr", "statutory masking", "please query",
]

# Registrant organisations that read like an investor rather than an operator.
INVESTOR_WORDS = ["capital", "equity", "partners", "ventures", "holdings",
                  "investment", "fund", "management"]

# Pieces used to split compound tokens into words for display and for the
# SEC name search ("pestcontrol" -> "Pest Control"). Tokens, fillers and
# suffixes are added automatically.
WORD_PARTS = [
    "and", "of", "control", "life", "safety", "fire", "protection", "door",
    "water", "damage", "repair", "removal", "heater", "care", "health",
    "hospital", "animal", "pet", "home", "senior", "living", "assisted",
    "primary", "urgent", "womens", "early", "learning", "property",
    "management", "community", "self", "storage", "soft", "conditioning",
    "treatment", "managed", "it", "physical", "speech", "mental", "financial",
    "advisors", "agency", "family", "hot", "tub", "outdoor", "kitchen", "bath",
    "body", "shop", "car", "wash", "spa", "overhead", "air", "improvement",
    "foundation", "crawl", "space", "seal", "coating", "service", "pros",
    "med",
]

# Real words the splitter must leave whole ("carpet" is not "car pet").
NO_SPLIT = {"carpet"}

# Tokens shown in capitals.
ACRONYMS = {"hvac", "hoa", "msp", "cpa", "cpas", "aba", "it", "usa"}
