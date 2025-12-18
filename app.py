# app.py - Complete Group/Join/Play Workflow

from flask import Flask, render_template, request, redirect, url_for
import json
import os
import random
import string
import time 
from werkzeug.security import generate_password_hash, check_password_hash # Secure PIN Hashing

# --- CONFIGURATION AND INITIALIZATION ---
app = Flask(__name__)
# IMPORTANT: Change this key for production security!
app.secret_key = 'super_secret_santa_key_12345' 

DATA_FILE = 'data_store.json'

def load_game_data():
    """Loads all group data from the JSON file."""
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, 'r') as f:
            try:
                data = json.load(f) or {"groups": {}}
                if "groups" not in data:
                    data = {"groups": {}}
                return data
            except json.JSONDecodeError:
                return {"groups": {}}
    return {"groups": {}}

def save_game_data(data):
    """Saves all group data back to the JSON file."""
    with open(DATA_FILE, 'w') as f:
        json.dump(data, f, indent=4)

def generate_unique_code(length=6):
    """Generates a random unique uppercase code for group ID."""
    chars = string.ascii_uppercase + string.digits
    data = load_game_data()
    while True:
        code = ''.join(random.choice(chars) for _ in range(length))
        if code not in data['groups']:
            return code

def generate_user_id(name, group_id):
    """Generates a unique ID using a hash of name + group_id + timestamp."""
    unique_string = name.lower() + group_id + str(time.time())
    return hex(hash(unique_string))[2:10].upper()

# --- ROUTES ---

@app.route('/')
def index():
    """Landing page with three buttons/forms."""
    # This route handles displaying errors/success messages from POST redirects
    error_join = request.args.get('error_join')
    success_join = request.args.get('success_join')
    error_play = request.args.get('error_play')
    
    return render_template('index.html', 
                           error_join=error_join, 
                           success_join=success_join, 
                           error_play=error_play)


@app.route('/admin/setup', methods=['GET', 'POST'])
def admin_setup():
    """Admin page to set Group Name and Secret Group Code."""
    if request.method == 'POST':
        group_name = request.form.get('group_name', '').strip()
        secret_group_code = request.form.get('secret_group_code', '').strip().upper() # Use uppercase for codes
        
        if not group_name or not secret_group_code:
            return render_template('admin_setup.html', error="Group Name and Secret Code are required.")
        
        # Check if code already exists (basic check, could be more robust)
        data = load_game_data()
        for g_id, g_data in data['groups'].items():
            if g_data['secret_group_code'] == secret_group_code:
                return render_template('admin_setup.html', error="This Secret Group Code is already in use. Please choose another.")
        
        # 1. Generate unique group ID
        group_id = generate_unique_code()
        
        # 2. Create the initial group structure
        group_data = {
            "group_name": group_name,
            "secret_group_code": secret_group_code,
            "participants": {},
            "matches": {}
        }
        
        # 3. Save the data
        data['groups'][group_id] = group_data
        save_game_data(data)

        # 4. Redirect to share the group details
        return redirect(url_for('admin_results', group_id=group_id))

    return render_template('admin_setup.html')


@app.route('/admin/results/<group_id>')
def admin_results(group_id):
    """Displays Group details, participant list, and Launch Draw button."""
    data = load_game_data()
    group = data['groups'].get(group_id)
    
    if not group:
        return redirect(url_for('index'))

    is_matched = bool(group['matches'])
    
    return render_template('admin_results.html', 
                           group_id=group_id, 
                           group_name=group['group_name'],
                           secret_group_code=group['secret_group_code'],
                           participants=group['participants'],
                           is_matched=is_matched,
                           error_msg=request.args.get('error_msg'),
                           success_msg=request.args.get('success_msg'))


@app.route('/join', methods=['POST'])
def join_group():
    """Handles participant registration (Name + Personal PIN creation)."""
    secret_group_code = request.form.get('secret_group_code_join', '').strip().upper()
    participant_name = request.form.get('participant_name', '').strip()
    personal_pin = request.form.get('personal_pin', '').strip()
    
    data = load_game_data()
    
    # 1. Find the Group
    group_id = None
    group = None
    for gid, g_data in data['groups'].items():
        if g_data['secret_group_code'] == secret_group_code:
            group_id = gid
            group = g_data
            break
            
    if not group:
        return redirect(url_for('index', error_join="Invalid Secret Group Code."))

    if not participant_name or len(personal_pin) != 4 or not personal_pin.isdigit():
        return redirect(url_for('index', error_join="Name is required, and PIN must be 4 digits."))

    # 2. Check for duplicate name (case-insensitive)
    for p_id, p_data in group['participants'].items():
        if p_data['name'].lower() == participant_name.lower():
            error_msg = f"Name '{participant_name}' already registered. Use 'Play Game' instead."
            return redirect(url_for('index', error_join=error_msg))
            
    # 3. Register the new participant
    user_id = generate_user_id(participant_name, group_id)
    
    group['participants'][user_id] = {
        "name": participant_name,
        "pin_hash": generate_password_hash(personal_pin), # Securely store the PIN hash
    }
    
    data['groups'][group_id] = group
    save_game_data(data)
    
    success_message = f"Registration successful! You have joined '{group['group_name']}'. Your Name: {participant_name}, PIN: {personal_pin}. Now wait for the Admin to launch the draw, then use the 'Play Game' button."
    return redirect(url_for('index', success_join=success_message))


@app.route('/play', methods=['POST'])
def play_game():
    """Handles the secure login for playing/drawing the partner."""
    secret_group_code = request.form.get('secret_group_code_play', '').strip().upper()
    participant_name = request.form.get('participant_name_play', '').strip()
    personal_pin = request.form.get('personal_pin_play', '').strip()
    
    data = load_game_data()
    
    # 1. Find the Group
    group_id = None
    group = None
    for gid, g_data in data['groups'].items():
        if g_data['secret_group_code'] == secret_group_code:
            group_id = gid
            group = g_data
            break
            
    if not group:
        return redirect(url_for('index', error_play="Invalid Secret Group Code."))

    # 2. Authenticate the User
    user_id = None
    
    for uid, p_data in group['participants'].items():
        # Check Name AND PIN
        if p_data["name"].lower() == participant_name.lower():
            # Check the hash for the PIN
            if check_password_hash(p_data["pin_hash"], personal_pin):
                user_id = uid
                break
            
    if not user_id:
        return redirect(url_for('index', error_play="Invalid Name or Personal PIN."))

    # 3. Check if matching is complete
    if not group['matches']:
        error_play = f"The draw for group '{group['group_name']}' has not been launched by the admin yet."
        return redirect(url_for('index', error_play=error_play))

    # Authentication successful, redirect to the draw page
    return redirect(url_for('draw_page', group_id=group_id, user_id=user_id))


@app.route('/admin/launch_draw/<group_id>')
def admin_launch_draw(group_id):
    """Admin launches the draw, running the guaranteed matching algorithm."""
    data = load_game_data()
    group = data['groups'].get(group_id)

    if not group:
        return redirect(url_for('index'))

    participants_ids = list(group['participants'].keys())
    if len(participants_ids) < 3:
        error_msg = f"Cannot launch draw for '{group['group_name']}': Need at least 3 registered players."
        return redirect(url_for('admin_results', group_id=group_id, error_msg=error_msg))

    if group['matches']:
        success_msg = f"Draw was already launched successfully on {time.ctime()}!"
        return redirect(url_for('admin_results', group_id=group_id, success_msg=success_msg))

    # --- GUARANTEED MATCHING (Derangement Algorithm) ---
    max_attempts = 100 
    final_matches = {}
    
    for attempts in range(max_attempts):
        givers = participants_ids.copy()
        random.shuffle(givers) 
        receivers = givers[1:] + givers[:1] 
        
        current_matches = dict(zip(givers, receivers))
        # Verify no self-matches (safety check)
        is_valid = all(giver_id != current_matches[giver_id] for giver_id in givers)
        
        if is_valid:
            final_matches = current_matches
            break
            
    if not final_matches:
        error_msg = "Critical Match Error: Could not generate a valid match. Contact support."
        return redirect(url_for('admin_results', group_id=group_id, error_msg=error_msg))

    # Save the matches
    group['matches'] = final_matches
    data['groups'][group_id] = group
    save_game_data(data)
    
    success_msg = f"Draw successfully launched! {len(participants_ids)} players matched. Participants can now use the 'Play Game' button."
    return redirect(url_for('admin_results', group_id=group_id, success_msg=success_msg))


@app.route('/game/<group_id>/<user_id>', methods=['GET'])
def draw_page(group_id, user_id):
    """Participant Drawing Page: Allows user to click to 'reveal' their pre-assigned match."""
    data = load_game_data()
    group = data['groups'].get(group_id)

    if not group or user_id not in group['participants']:
        return redirect(url_for('index'))

    drawer_name = group['participants'][user_id]['name']
    
    if user_id in group['matches']:
        return render_template('draw_page.html', drawer_name=drawer_name, group_id=group_id, user_id=user_id)
    
    # If somehow they reach here and there is no match, go home
    return redirect(url_for('index'))


@app.route('/game/<group_id>/<user_id>/reveal', methods=['POST'])
def reveal_partner(group_id, user_id):
    """Handles the POST request from the Gift Box click and redirects to the result."""
    return redirect(url_for('show_result', group_id=group_id, user_id=user_id))
    
    
@app.route('/result/<group_id>/<user_id>')
def show_result(group_id, user_id):
    """Displays the assigned secret partner by looking up the pre-calculated match."""
    data = load_game_data()
    group = data['groups'].get(group_id)

    if not group or user_id not in group['participants']:
        return redirect(url_for('index'))
    
    if user_id not in group['matches']:
        return redirect(url_for('index', error_play="Match data is missing. Contact the admin."))

    # Get the partner's ID and Name
    partner_id = group['matches'][user_id]
    
    # We must retrieve the partner's name from the participants list
    if partner_id in group['participants']:
        partner_name = group['participants'][partner_id]['name']
    else:
        partner_name = "ERROR: Partner Name Not Found" 

    drawer_name = group['participants'][user_id]['name']

    return render_template('result.html', 
                           drawer_name=drawer_name,
                           partner_name=partner_name)


# --- RUN THE APPLICATION ---
# if not os.path.exists(DATA_FILE):
#        save_game_data({"groups": {}})
#   app.run(debug=True)
# app.py (Bottom Section)

# ... (rest of the code) ...

# --- RUN THE APPLICATION ---
if __name__ == '__main__':
    if not os.path.exists(DATA_FILE):
        save_game_data({"groups": {}})
    
    app.run(host='0.0.0.0', port=5000, debug=True)
