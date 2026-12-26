"""Enter service credentials locally without exposing them in shell history."""
from pathlib import Path
from getpass import getpass
import os
root=Path(__file__).resolve().parents[1]; path=root/'.env'
lines=path.read_text().splitlines() if path.exists() else []
fields=[('CDSE_CLIENT_ID','Copernicus Sentinel Hub client ID'),('CDSE_CLIENT_SECRET','Copernicus Sentinel Hub client secret'),('CAMS_ADS_TOKEN','CAMS Atmosphere Data Store token')]
print('Enter credentials locally. Press Enter to skip any field. Input is hidden.')
for key,label in fields:
    val=getpass(label+': ').strip()
    if not val: continue
    if '\n' in val or '\r' in val: raise ValueError('Credential must be one line')
    lines=[line for line in lines if not line.startswith(key+'=')]; lines.append(key+'='+val)
path.write_text('\n'.join(lines)+'\n'); os.chmod(path,0o600)
print('Local .env updated. Credentials were not printed.')
