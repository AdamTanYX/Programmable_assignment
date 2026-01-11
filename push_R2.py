import os
import pynetbox
from jinja2 import Environment, FileSystemLoader
from netmiko import ConnectHandler

# --- 1. NETBOX SETUP ---
nb = pynetbox.api(
    'http://localhost:8000',
    token='62fd4b61f5c3c15763f9737ad989bf3ad1271c7d' 
)

# Fetch the device named 'R2'
# 'R2' here must match the Device Name exactly as it appears in NetBox.
# --- 1. NETBOX SETUP ---
target_device_name = 'R2'
target_site_slug = 'programmable' # The specific site you want to allow

print(f"Fetching device '{target_device_name}' from NetBox...")
device = nb.dcim.devices.get(name=target_device_name)

# CHECK 1: Does the device exist?
if device is None:
    print(f"Error: Device '{target_device_name}' not found in NetBox.")
    exit()

# CHECK 2: Is the device in the correct Site?
# We check 'slug' because it is always lowercase and handles spaces better than 'name'
if device.site.slug != target_site_slug:
    print(f"CRITICAL ERROR: Device '{device.name}' belongs to site '{device.site.name}', not '{target_site_slug}'.")
    print("Aborting configuration push to prevent accidents.")
    exit()

# CHECK 3: Does it have an IP?
if device.primary_ip:
    device_ip = str(device.primary_ip).split('/')[0]
else:
    print("Error: Device has no Primary IP assigned.")
    exit()


print(f"Validation successful: '{device.name}' is in site '{device.site.name}' with IP {device_ip}.")
# --- 2. BUILD DATA DICTIONARY ---
# We build the dictionary structure that Netmiko and Jinja expect.
# Note: NetBox API does not return passwords for security. You must supply them 
# via environment variables, input(), or a secrets manager.
device_data = {
    "host": device_ip,
    "username": "admin",          # Replace or use os.getenv('DEVICE_USER')
    "password": "admin",    # Replace or use os.getenv('DEVICE_PASS')
    "device_type": "cisco_ios",   # You could also pull this from device.platform.slug if mapped correctly
    
    # This pulls the YAML/JSON data you stored in NetBox
    "config_context": device.config_context 
}

# --- 3. FUNCTIONS ---

def render_config(data, template_file):
    """
    Loads J2 template and renders it with data.
    template_file: The string name of your .j2 file (e.g., 'cisco_router.j2')
    """
    # Initialize Jinja2 environment
    env = Environment(loader=FileSystemLoader('.'), trim_blocks=True, lstrip_blocks=True)
    
    # Load the specific template file
    template = env.get_template(template_file)
    
    # Render using the data inside 'config_context'
    return template.render(**data['config_context'])

def push_to_device(device_params, commands):
    """Connects to device via SSH and pushes config"""
    # Create a copy of params to avoid modifying the original dictionary for Jinja
    # Netmiko doesn't need 'config_context', so we filter it out to be safe
    netmiko_params = {
        "host": device_params["host"],
        "username": device_params["username"],
        "password": device_params["password"],
        "device_type": device_params["device_type"],
    }

    print(f"Connecting to {netmiko_params['host']}...")
    
    try:
        with ConnectHandler(**netmiko_params) as net_connect:
            print("Connected. Entering Enable mode...")
            net_connect.enable()
            
            config_lines = commands.splitlines()
            
            print("Sending configuration...")
            output = net_connect.send_config_set(config_lines)
            print(output)
            
            # net_connect.save_config()
            # print("Configuration saved.")
            
    except Exception as e:
        print(f"Failed to configure device: {e}")

# --- 4. MAIN EXECUTION ---
if __name__ == "__main__":
    # Check if config context exists
    if not device_data['config_context']:
        print("Error: No Config Context data found for this device in NetBox.")
    else:
        # Render the configuration
        print("Generating configuration from template...")
        
        # WE PASS THE TEMPLATE FILENAME HERE
        ios_config = render_config(device_data, 'R2.j2') 
        
        # Verify Output
        print("\n--- GENERATED CONFIGURATION ---")
        print(ios_config)
        print("-------------------------------\n")

        # Push to device (Uncomment when ready)
        push_to_device(device_data, ios_config)