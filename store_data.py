"""General shop product types; confirm actual stock and brand with the shop."""
CATEGORIES = [
    ('building','Building materials','Cement, steel and supplies for every stage of construction.','Cement | TMT | Binding wire','▦',[
        ('PPC cement','bag'),('OPC 53 grade cement','bag'),('Weather-resistant cement','bag'),('TMT steel bars','tonne'),('Binding wire','kg'),('Construction nails','kg'),('Granite and marble','sq ft')]),
    ('plumbing','Pipes & fittings','Plumbing, water supply, drainage and fittings.','CPVC | UPVC | SWR','◉',[
        ('CPVC pipe','length'),('UPVC pipe','length'),('SWR drainage pipe','length'),('Elbow fitting','piece'),('Tee fitting','piece'),('Ball valve','piece'),('Solvent cement','tin'),('Floor trap','piece')]),
    ('tools','Tools & accessories','Reliable tools and everyday workshop essentials.','Hand tools | Power tools','⚒',[
        ('Hammer','piece'),('Screwdriver set','set'),('Spanner set','set'),('Measuring tape','piece'),('Electric drill','piece'),('Drill bit set','set'),('Safety helmet','piece'),('Work gloves','pair')]),
    ('fasteners','Fasteners & screws','Secure fixings for wood, metal and masonry.','Screws | Bolts | Anchors','⊕',[
        ('Wood screws','box'),('Machine screws','box'),('Nuts and bolts','pack'),('Wall anchors','pack'),('Washers','pack'),('Self-tapping screws','box')]),
    ('electrical','Electrical hardware','Electrical supplies for homes, shops and job sites.','Wire | Switches | MCB','ϟ',[
        ('FR electrical wire','coil'),('PVC conduit','length'),('Armoured cable','metre'),('Modular switch','piece'),('Socket outlet','piece'),('MCB','piece'),('LED bulb','piece'),('Distribution board','piece')]),
    ('paint','Paints & finishing','Surface preparation, protection and finishing materials.','Paint | Putty | Primer','▰',[
        ('Wall putty','bag'),('Wall primer','tin'),('Interior emulsion','tin'),('Exterior paint','tin'),('Enamel paint','tin'),('Waterproofing compound','container'),('Paint brush','piece'),('Paint roller','piece')]),
    ('bath','Bath & sanitaryware','Bathroom fittings and sanitary fixtures.','Basin | Faucet | Shower','◫',[
        ('Water closet','piece'),('Wash basin','piece'),('Basin mixer','piece'),('Kitchen faucet','piece'),('Shower head','piece'),('Health faucet','piece'),('Angle valve','piece')]),
    ('tiles','Tiles & tile chemicals','Flooring and finishing for kitchens, bathrooms and more.','Tiles | Adhesives | Grout','▧',[
        ('Vitrified floor tile','box'),('Bathroom wall tile','box'),('Parking tile','box'),('Tile adhesive','bag'),('Tile grout','pack'),('Tile levelling system','pack')]),
]
SCHEMA = """
CREATE TABLE IF NOT EXISTS shop_general(
 id INTEGER PRIMARY KEY, category TEXT NOT NULL, name TEXT NOT NULL, unit TEXT NOT NULL,
 UNIQUE(category,name));
CREATE TABLE IF NOT EXISTS shop_cart(
 session_token TEXT NOT NULL REFERENCES sessions(token) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('general','catalog')), item_id INTEGER NOT NULL,
 qty INTEGER NOT NULL CHECK(qty BETWEEN 1 AND 10000),
 PRIMARY KEY(session_token,kind,item_id));
CREATE TABLE IF NOT EXISTS shop_orders(
 id INTEGER PRIMARY KEY, tracking_hash TEXT UNIQUE NOT NULL,
 user_id INTEGER REFERENCES users(id), name TEXT NOT NULL, phone TEXT NOT NULL,
 address TEXT NOT NULL, note TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'requested',
 quote_paise INTEGER CHECK(quote_paise>=0), admin_note TEXT NOT NULL DEFAULT '',
 consent_at INTEGER NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS shop_order_lines(
 id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL REFERENCES shop_orders(id),
 kind TEXT NOT NULL, item_id INTEGER NOT NULL, name TEXT NOT NULL,
 brand TEXT NOT NULL, code TEXT NOT NULL, unit TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty>0));
CREATE INDEX IF NOT EXISTS shop_order_user ON shop_orders(user_id,id);
"""
def seed(c):
    c.executescript(SCHEMA)
    c.executemany('INSERT OR IGNORE INTO shop_general(category,name,unit) VALUES(?,?,?)',
                  [(key,name,unit) for key,_,_,_,_,items in CATEGORIES for name,unit in items])
