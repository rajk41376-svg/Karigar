from datetime import datetime
import sqlite3
from app import DB
if not DB.exists(): raise SystemExit('No database yet. Start app.py first.')
folder=DB.parent/'backups'; folder.mkdir(exist_ok=True)
target=folder/('karigar-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'.sqlite3')
with sqlite3.connect(DB) as source, sqlite3.connect(target) as dest:
    source.backup(dest)
print('Backup saved:',target)
