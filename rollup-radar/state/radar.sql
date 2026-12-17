BEGIN TRANSACTION;
CREATE TABLE candidates (
    domain TEXT PRIMARY KEY,
    first_seen TEXT,              -- date of the list it appeared in
    trade TEXT, brand TEXT, token TEXT, filler TEXT, suffix TEXT,
    name_guess TEXT, initials TEXT,
    created TEXT, registrar TEXT, registrant TEXT, nameservers TEXT,
    rdap_checked TEXT, edgar_checked TEXT,
    score INTEGER, reasons TEXT, verified INTEGER DEFAULT 0
);
INSERT INTO "candidates" VALUES('audiencebuildinggroup.com','2026-12-13','Construction','audience','building','','group','Audience Building Group','ABG','2026-12-11','Spaceship, Inc.',NULL,'launch1.spaceship.net,launch2.spaceship.net','2026-12-17','2026-12-17',5,'["+3 Construction name with a holding-company suffix (group)", "+1 coined brand ''audience''", "+1 Construction names are spiking this week"]',0);
INSERT INTO "candidates" VALUES('greatergoodstaffingpartners.com','2026-12-13','Staffing','greatergood','staffing','','partners','Greatergood Staffing Partners','GSP','2026-12-11','GoDaddy.com, LLC',NULL,'ns53.domaincontrol.com,ns54.domaincontrol.com','2026-12-17','2026-12-17',5,'["+3 Staffing name with a holding-company suffix (partners)", "+1 ''partners'' reads more like a platform than ''group''", "+1 coined brand ''greatergood''"]',0);
INSERT INTO "candidates" VALUES('expertcleaninggroupinc.com','2026-12-13','Cleaning','expert','cleaning','','group','Expert Cleaning Group','ECG','2026-12-11','HOSTINGER operations, UAB',NULL,'cosmos.dns-parking.com,nova.dns-parking.com','2026-12-17','2026-12-17',4,'["+3 Cleaning name with a holding-company suffix (group)", "+1 coined brand ''expert''"]',0);
INSERT INTO "candidates" VALUES('pilotinsurancepartners.com','2026-12-13','Insurance Agency','pilot','insurance','','partners','Pilot Insurance Partners','PIP','2026-12-11','NameCheap, Inc.',NULL,'dns1.registrar-servers.com,dns2.registrar-servers.com','2026-12-17','2026-12-17',5,'["+3 Insurance Agency name with a holding-company suffix (partners)", "+1 ''partners'' reads more like a platform than ''group''", "+1 coined brand ''pilot''"]',0);
INSERT INTO "candidates" VALUES('aphainsurancegroup.com','2026-12-13','Insurance Agency','apha','insurance','','group','Apha Insurance Group','AIG','2026-12-11','DropCatch.com 1717 LLC',NULL,'ns1.namebrightdns.com,ns2.namebrightdns.com','2026-12-17','2026-12-17',4,'["+3 Insurance Agency name with a holding-company suffix (group)", "+1 coined brand ''apha''"]',0);
INSERT INTO "candidates" VALUES('gaitanbuildinggroup.com','2026-12-13','Construction','gaitan','building','','group','Gaitan Building Group','GBG','2026-12-11','Squarespace Domains II LLC',NULL,'nsb1.squarespacedns.com,nsb2.squarespacedns.com,nsb3.squarespacedns.com,nsb4.squarespacedns.com','2026-12-17','2026-12-17',4,'["+3 Construction name with a holding-company suffix (group)", "+1 coined brand ''gaitan''"]',0);
INSERT INTO "candidates" VALUES('montrealmedicalgroup.com','2026-12-14','Physician Practices','montreal','medical','','group','Montreal Medical Group','MMG','2026-12-12','HOSTINGER operations, UAB',NULL,'cosmos.dns-parking.com,nova.dns-parking.com','2026-12-17','2026-12-17',4,'["+3 Physician Practices name with a holding-company suffix (group)", "+1 coined brand ''montreal''"]',0);
INSERT INTO "candidates" VALUES('caloosamedicalgroup.com','2026-12-15','Physician Practices','caloosa','medical','','group','Caloosa Medical Group','CMG','2026-12-13','GoDaddy.com, LLC',NULL,'ns69.domaincontrol.com,ns70.domaincontrol.com','2026-12-17','2026-12-17',4,'["+3 Physician Practices name with a holding-company suffix (group)", "+1 coined brand ''caloosa''"]',0);
INSERT INTO "candidates" VALUES('boldbuildersgroup.com','2026-12-15','Construction','bold','builders','','group','Bold Builders Group','BBG','2026-12-13','NameCheap, Inc.',NULL,'dns1.registrar-servers.com,dns2.registrar-servers.com','2026-12-17','2026-12-17',4,'["+3 Construction name with a holding-company suffix (group)", "+1 coined brand ''bold''"]',0);
INSERT INTO "candidates" VALUES('everwealthgroup.com','2026-12-15','Wealth Management','ever','wealth','','group','Ever Wealth Group','EWG','2026-12-13','DropCatch.com 1586 LLC',NULL,'ns1.afternic.com,ns2.afternic.com','2026-12-17','2026-12-17',4,'["+3 Wealth Management name with a holding-company suffix (group)", "+1 coined brand ''ever''"]',0);
INSERT INTO "candidates" VALUES('jetbuildinggroup.com','2026-12-15','Construction','jet','building','','group','Jet Building Group','JBG','2026-12-13','Cloudflare, Inc.',NULL,'dorthy.ns.cloudflare.com,louis.ns.cloudflare.com','2026-12-17','2026-12-17',4,'["+3 Construction name with a holding-company suffix (group)", "+1 coined brand ''jet''"]',0);
INSERT INTO "candidates" VALUES('redwoodgrovetherapygroup.com','2026-12-15','Therapy & Rehab','redwoodgrove','therapy','','group','Redwoodgrove Therapy Group','RTG','2026-12-13','Wix.com Ltd.',NULL,'ns6.wixdns.net,ns7.wixdns.net','2026-12-17','2026-12-17',4,'["+3 Therapy & Rehab name with a holding-company suffix (group)", "+1 coined brand ''redwoodgrove''"]',0);
INSERT INTO "candidates" VALUES('riversidecamedicalgroup.com','2026-12-15','Physician Practices','riversideca','medical','','group','Riversideca Medical Group','RMG','2026-12-13','Network Solutions, LLC',NULL,'ns81.worldnic.com,ns82.worldnic.com','2026-12-17','2026-12-17',4,'["+3 Physician Practices name with a holding-company suffix (group)", "+1 coined brand ''riversideca''"]',0);
INSERT INTO "candidates" VALUES('joinwealthcollective.com','2026-12-15','Wealth Management','join','wealth','','collective','Join Wealth Collective','JWC','2026-12-13','GoDaddy.com, LLC',NULL,'ns69.domaincontrol.com,ns70.domaincontrol.com','2026-12-17','2026-12-17',5,'["+3 Wealth Management name with a holding-company suffix (collective)", "+1 ''collective'' reads more like a platform than ''group''", "+1 coined brand ''join''"]',0);
INSERT INTO "candidates" VALUES('rubinwealthgroup.com','2026-12-15','Wealth Management','rubin','wealth','','group','Rubin Wealth Group','RWG','2026-12-13','NameCheap, Inc.',NULL,'arushi.ns.cloudflare.com,jimmy.ns.cloudflare.com','2026-12-17','2026-12-17',4,'["+3 Wealth Management name with a holding-company suffix (group)", "+1 coined brand ''rubin''"]',0);
INSERT INTO "candidates" VALUES('omahafencecompanies.com','2026-12-15','Fencing','omaha','fence','','companies','Omaha Fence Companies','OFC','2026-12-13','Cloudflare, Inc.',NULL,'jade.ns.cloudflare.com,yevgen.ns.cloudflare.com','2026-12-17','2026-12-17',3,'["+3 Fencing name with a holding-company suffix (companies)", "+1 ''companies'' reads more like a platform than ''group''", "-1 place name in ''omaha'': likely a local operator"]',0);
INSERT INTO "candidates" VALUES('ravertconstructiongroup.com','2026-12-15','Construction','ravert','construction','','group','Ravert Construction Group','RCG','2026-12-13','HOSTINGER operations, UAB',NULL,'apollo.dns-parking.com,athena.dns-parking.com','2026-12-17','2026-12-17',4,'["+3 Construction name with a holding-company suffix (group)", "+1 coined brand ''ravert''"]',0);
INSERT INTO "candidates" VALUES('cqcbuildersgroup.com','2026-12-16','Construction','cqc','builders','','group','Cqc Builders Group','CBG','2026-12-14','Dominet (HK) Limited',NULL,'connie.ns.cloudflare.com,valentin.ns.cloudflare.com','2026-12-17','2026-12-17',4,'["+3 Construction name with a holding-company suffix (group)", "+1 coined brand ''cqc''"]',0);
INSERT INTO "candidates" VALUES('arzmedicalgroup.com','2026-12-16','Physician Practices','arz','medical','','group','Arz Medical Group','AMG','2026-12-14','DomainRegistry.com LLC',NULL,'ns1.hosting.businessidentity.llc,ns2.hosting.businessidentity.llc','2026-12-17','2026-12-17',4,'["+3 Physician Practices name with a holding-company suffix (group)", "+1 coined brand ''arz''"]',0);
INSERT INTO "candidates" VALUES('royalvisiongroup.com','2026-12-16','Eye Care','royal','vision','','group','Royal Vision Group','RVG','2026-12-14','DropCatch.com 1551 LLC',NULL,'nsg1.namebrightdns.com,nsg2.namebrightdns.com','2026-12-17','2026-12-17',4,'["+3 Eye Care name with a holding-company suffix (group)", "+1 coined brand ''royal''"]',0);
INSERT INTO "candidates" VALUES('clarksvillefencepartners.com','2026-12-16','Fencing','clarksville','fence','','partners','Clarksville Fence Partners','CFP','2026-12-14','Cloudflare, Inc.',NULL,'lloyd.ns.cloudflare.com,opal.ns.cloudflare.com','2026-12-17','2026-12-17',5,'["+3 Fencing name with a holding-company suffix (partners)", "+1 ''partners'' reads more like a platform than ''group''", "+1 coined brand ''clarksville''"]',0);
CREATE TABLE filings (
    domain TEXT, adsh TEXT, cik TEXT, entity TEXT, match TEXT,
    file_date TEXT, form TEXT, industry TEXT, fund_type TEXT,
    amount_offered INTEGER, amount_sold INTEGER, first_sale TEXT,
    location TEXT, persons TEXT, url TEXT,
    found_on TEXT,                -- the day the radar first saw this filing
    PRIMARY KEY (domain, adsh)
);
CREATE TABLE scans (
    scan_date TEXT PRIMARY KEY,   -- the date of the domain list
    source TEXT,
    total INTEGER,
    flagged INTEGER,
    ran_at TEXT
);
INSERT INTO "scans" VALUES('2026-12-13','WhoisDS 2026-12-13',70000,6,'2026-12-17T21:47:28');
INSERT INTO "scans" VALUES('2026-12-14','WhoisDS 2026-12-14',70000,1,'2026-12-17T21:47:45');
INSERT INTO "scans" VALUES('2026-12-15','WhoisDS 2026-12-15',70000,10,'2026-12-17T21:47:50');
INSERT INTO "scans" VALUES('2026-12-16','WhoisDS 2026-12-16',70000,4,'2026-12-17T21:48:14');
CREATE INDEX idx_cand_seen ON candidates(first_seen);
COMMIT;
