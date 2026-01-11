import time
import pynetbox
from jinja2 import Environment, FileSystemLoader
from netmiko import ConnectHandler, redispatch

# --- 1. CONFIGURATION ---
NETBOX_URL = 'http://localhost:8000'
NETBOX_TOKEN = '62fd4b61f5c3c15763f9737ad989bf3ad1271c7d'

# The Gateway / Jump Host (R2)
JUMP_HOST = {
    'device_type': 'cisco_ios',
    'host': '148.89.71.71',  # R2's Management IP
    'username': 'admin',     # Credentials for R2
    'password': 'admin',
}

# Credentials for the DSWs (assuming they share creds, otherwise fetch from secrets)
DSW_CREDS = {
    'username': 'admin',
    'password': 'admin'
}

# --- 2. SETUP NETBOX ---
nb = pynetbox.api(NETBOX_URL, token=NETBOX_TOKEN)

def get_dsw_devices(site_slug):
    """Fetch devices with role 'distribution-switch' from the site"""
    devices = nb.dcim.devices.filter(site=site_slug, role='distribution')
    return list(devices)

def render_config(device, template_name='DSW.j2'):
    """Render config using device context"""
    if not device.config_context:
        return None
    
    env = Environment(loader=FileSystemLoader('.'), trim_blocks=True, lstrip_blocks=True)
    template = env.get_template(template_name)
    data = device.config_context
    return template.render(**data)

def push_config_via_vrf_jump(target_ip, commands):
    """
    1. Connects to Jump Host (R2)
    2. SSHs from R2 -> Target (DSW) using VRF MGMT
    3. Redispatches Netmiko
    4. Pushes Config
    """
    print(f"  [1/4] Connecting to Jump Host (R2)...")
    
    try:
        # Connect to R2
        net_connect = ConnectHandler(**JUMP_HOST)
        
        print(f"  [2/4] Jumping from R2 -> Target ({target_ip}) via VRF mgmt...")
        
        # --- COMMAND MODIFIED HERE ---
        # We add '-vrf mgmt' to the Cisco IOS ssh command.
        # Syntax: ssh -l <user> -vrf <vrf_name> <ip_address>
        ssh_command = f"ssh -l {DSW_CREDS['username']} -vrf mgmt {target_ip}\n"
        
        net_connect.write_channel(ssh_command)
        time.sleep(1) 
        
        # Read output to see if we got the password prompt
        # Note: If the VRF doesn't exist or IP is unreachable, this will timeout/fail
        output = net_connect.read_until_pattern(pattern=r"assword:")
        
        # Send DSW password
        net_connect.write_channel(f"{DSW_CREDS['password']}\n")
        
        # Switch Netmiko control to the new session
        redispatch(net_connect, device_type='cisco_ios')
        
        # Verify connection
        prompt = net_connect.find_prompt()
        print(f"  [3/4] Connected to DSW prompt: {prompt}")
        
        # Push Config
        print(f"  [4/4] Sending configuration...")
        net_connect.enable() 
        output = net_connect.send_config_set(commands.splitlines())
        print(output)
        
        # Save and Close
        # net_connect.save_config()
        net_connect.disconnect()
        print("  Done.\n")
        
    except Exception as e:
        print(f"  FAILED: {e}\n")

# --- 3. MAIN EXECUTION ---
if __name__ == "__main__":
    
    print("Fetching DSWs from NetBox...")
    dsw_list = get_dsw_devices('programmable')
    
    if not dsw_list:
        print("No Distribution Switches found in site 'programmable'.")
        exit()

    for dsw in dsw_list:
        print(f"Processing Device: {dsw.name}")
        
        if not dsw.primary_ip:
            print(f"  Skipping {dsw.name}: No Primary IP.")
            continue
            
        dsw_ip = str(dsw.primary_ip).split('/')[0]
        
        # Generate the config for this specific DSW
        # Ensure 'cisco_router.j2' exists and matches the DSW's data structure
        config = render_config(dsw, 'DSW.j2') 
        
        if config:
            push_config_via_vrf_jump(dsw_ip, config)
        else:
            print(f"  Skipping {dsw.name}: No Config Context found.")