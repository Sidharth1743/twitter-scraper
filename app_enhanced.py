from flask import Flask, render_template, send_from_directory, jsonify, request
import os
import json
import asyncio
import threading
from datetime import datetime
from twitter import download_tweets_and_media, search_tweets_by_keyword, check_new_tweets_for_user
import time

app = Flask(__name__)

# Global state for scraping progress
scraping_status = {
    'is_running': False,
    'current_user': None,
    'progress': 0,
    'message': '',
    'completed_users': []
}

# Global monitoring state
monitoring_state = {
    'is_active': False,
    'users': [],
    'start_date': None,
    'end_date': None,
    'last_check': None,
    'new_tweets_count': {},
    'last_tweet_ids': {},
    'check_interval': 300,  # 5 minutes in seconds
    'thread': None
}

# History and preferences file
HISTORY_FILE = 'scraping_history.json'
PREFERENCES_FILE = 'preferences.json'
USERS_FILE = 'users_list.json'

def load_users_list():
    """Load the list of users"""
    if os.path.exists(USERS_FILE):
        with open(USERS_FILE, 'r') as f:
            return json.load(f)
    # Default users if file doesn't exist
    return ['challaire', 'atmghn', 'BasselDiebo']

def save_users_list(users):
    """Save the list of users"""
    with open(USERS_FILE, 'w') as f:
        json.dump(users, f, indent=2)

def load_history():
    """Load scraping history"""
    if os.path.exists(HISTORY_FILE):
        with open(HISTORY_FILE, 'r') as f:
            return json.load(f)
    return []

def save_history(entry):
    """Save scraping history entry"""
    history = load_history()
    history.insert(0, entry)  # Add to beginning
    # Keep only last 50 entries
    history = history[:50]
    with open(HISTORY_FILE, 'w') as f:
        json.dump(history, f, indent=2)

def load_preferences():
    """Load user preferences"""
    if os.path.exists(PREFERENCES_FILE):
        with open(PREFERENCES_FILE, 'r') as f:
            return json.load(f)
    return {'last_users': [], 'last_date_range': {}}

def save_preferences(prefs):
    """Save user preferences"""
    with open(PREFERENCES_FILE, 'w') as f:
        json.dump(prefs, f, indent=2)

def get_all_download_folders():
    """
    Get all download folders with tweets_index.json
    Includes both user folders and keyword folders
    Returns list of (folder_name, username/keyword, mod_time, tweet_count, type)
    """
    folders = []
    for item in os.listdir('.'):
        if os.path.isdir(item) and ('_media_' in item or item.startswith('keyword_')):
            json_path = os.path.join(item, 'tweets_index.json')
            if os.path.exists(json_path):
                # Determine if it's a keyword folder or user folder
                is_keyword = item.startswith('keyword_')

                if is_keyword:
                    # keyword_spineDAO_20251001_to_20251027 -> spineDAO
                    # Remove 'keyword_' prefix and extract keyword before date pattern
                    import re
                    match = re.match(r'keyword_(.+?)_(\d{8})_to_(\d{8})', item)
                    if match:
                        username = match.group(1)  # Extract keyword
                    else:
                        username = item.split('_', 1)[1].split('_20')[0]  # Fallback
                    folder_type = 'keyword'
                else:
                    # challaire_media_20251001_to_20251027 -> challaire
                    username = item.split('_media_')[0]
                    folder_type = 'user'

                mod_time = os.path.getmtime(item)

                # Count tweets
                with open(json_path, 'r') as f:
                    tweets = json.load(f)
                    tweet_count = len(tweets)

                folders.append({
                    'folder': item,
                    'username': username,
                    'modified': mod_time,
                    'tweet_count': tweet_count,
                    'type': folder_type
                })

    return folders

def load_tweets_from_multiple_users(usernames):
    """
    Load tweets from multiple users and merge them chronologically
    """
    all_tweets = []

    for folder_info in get_all_download_folders():
        if folder_info['username'] in usernames:
            json_path = os.path.join(folder_info['folder'], 'tweets_index.json')

            with open(json_path, 'r', encoding='utf-8') as f:
                tweets = json.load(f)

            # Add folder and username info to each tweet
            for tweet in tweets:
                tweet['folder'] = folder_info['folder']
                if tweet.get('type') == 'ORIGINAL' and 'original_author' not in tweet:
                    tweet['original_author'] = folder_info['username']

            all_tweets.extend(tweets)

    # Sort by date (most recent first)
    all_tweets.sort(key=lambda x: x.get('date', ''), reverse=True)

    return all_tweets

def load_tweets_from_keyword(keyword):
    """
    Load tweets from a keyword search folder
    """
    all_tweets = []

    for folder_info in get_all_download_folders():
        if folder_info['type'] == 'keyword' and folder_info['username'] == keyword:
            json_path = os.path.join(folder_info['folder'], 'tweets_index.json')

            with open(json_path, 'r', encoding='utf-8') as f:
                tweets = json.load(f)

            # Add folder info to each tweet
            for tweet in tweets:
                tweet['folder'] = folder_info['folder']
                if tweet.get('type') == 'ORIGINAL' and 'original_author' not in tweet:
                    # For keyword searches, original_author is already set in the tweet
                    pass

            all_tweets.extend(tweets)

    # Sort by date (most recent first)
    all_tweets.sort(key=lambda x: x.get('date', ''), reverse=True)

    return all_tweets

def get_last_tweet_id_for_user(username):
    """
    Get the most recent tweet ID for a user from their folder
    """
    for folder_info in get_all_download_folders():
        if folder_info['username'] == username and folder_info['type'] == 'user':
            json_path = os.path.join(folder_info['folder'], 'tweets_index.json')

            with open(json_path, 'r', encoding='utf-8') as f:
                tweets = json.load(f)

            if tweets:
                # Sort by date and get most recent
                tweets.sort(key=lambda x: x.get('date', ''), reverse=True)
                return tweets[0]['id']

    return None

def monitor_users_loop():
    """
    Background loop that checks for new tweets every 5 minutes
    """
    global monitoring_state

    async def check_all_users():
        global monitoring_state

        while monitoring_state['is_active']:
            print(f"[Monitoring] Checking for new tweets at {datetime.now()}")

            for username in monitoring_state['users']:
                try:
                    last_tweet_id = monitoring_state['last_tweet_ids'].get(username)

                    if not last_tweet_id:
                        # Get last tweet ID from folder
                        last_tweet_id = get_last_tweet_id_for_user(username)
                        if last_tweet_id:
                            monitoring_state['last_tweet_ids'][username] = last_tweet_id
                        else:
                            print(f"[Monitoring] No tweets found for @{username}")
                            continue

                    # Check for new tweets
                    new_tweets = await check_new_tweets_for_user(
                        username,
                        last_tweet_id,
                        monitoring_state['start_date'],
                        monitoring_state['end_date']
                    )

                    if new_tweets:
                        count = len(new_tweets)
                        print(f"[Monitoring] Found {count} new tweets for @{username}")

                        # Update state
                        monitoring_state['new_tweets_count'][username] = \
                            monitoring_state['new_tweets_count'].get(username, 0) + count

                        # Update last tweet ID to most recent
                        monitoring_state['last_tweet_ids'][username] = new_tweets[0]['id']

                except Exception as e:
                    print(f"[Monitoring] Error checking @{username}: {e}")

            monitoring_state['last_check'] = datetime.now().isoformat()

            # Wait 5 minutes before next check
            for _ in range(monitoring_state['check_interval']):
                if not monitoring_state['is_active']:
                    break
                await asyncio.sleep(1)

    # Run in new event loop
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(check_all_users())
    loop.close()

def run_scraper_in_background(usernames, start_date, end_date, max_tweets):
    """
    Run the scraper for multiple users in a background thread
    """
    global scraping_status

    async def scrape_all():
        global scraping_status

        scraping_status['is_running'] = True
        scraping_status['completed_users'] = []
        scraping_status['progress'] = 0

        total_users = len(usernames)

        for idx, username in enumerate(usernames):
            scraping_status['current_user'] = username
            scraping_status['message'] = f'Scraping @{username}...'
            scraping_status['progress'] = int((idx / total_users) * 100)

            try:
                await download_tweets_and_media(username, start_date, end_date, max_tweets)
                scraping_status['completed_users'].append(username)

                # Save to history
                save_history({
                    'username': username,
                    'start_date': start_date,
                    'end_date': end_date,
                    'timestamp': datetime.now().isoformat(),
                    'status': 'success'
                })

            except Exception as e:
                print(f"Error scraping {username}: {e}")
                save_history({
                    'username': username,
                    'start_date': start_date,
                    'end_date': end_date,
                    'timestamp': datetime.now().isoformat(),
                    'status': 'error',
                    'error': str(e)
                })

        scraping_status['is_running'] = False
        scraping_status['current_user'] = None
        scraping_status['message'] = f'✓ Completed! Scraped {len(scraping_status["completed_users"])} users'
        scraping_status['progress'] = 100

        # Auto-start monitoring for successfully scraped users
        if scraping_status['completed_users']:
            print(f"[Auto-monitor] Starting monitoring for {len(scraping_status['completed_users'])} users")
            start_monitoring(scraping_status['completed_users'], start_date, end_date)

    # Run in new event loop
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(scrape_all())
    loop.close()

def start_monitoring(usernames, start_date, end_date):
    """
    Start monitoring users for new tweets
    """
    global monitoring_state

    if monitoring_state['is_active']:
        # Update users list
        monitoring_state['users'] = list(set(monitoring_state['users'] + usernames))
    else:
        monitoring_state['is_active'] = True
        monitoring_state['users'] = usernames
        monitoring_state['start_date'] = start_date
        monitoring_state['end_date'] = end_date
        monitoring_state['new_tweets_count'] = {u: 0 for u in usernames}
        monitoring_state['last_tweet_ids'] = {}

        # Start monitoring thread
        thread = threading.Thread(target=monitor_users_loop)
        thread.daemon = True
        thread.start()
        monitoring_state['thread'] = thread

def stop_monitoring():
    """
    Stop monitoring all users
    """
    global monitoring_state

    monitoring_state['is_active'] = False
    monitoring_state['users'] = []
    monitoring_state['new_tweets_count'] = {}
    monitoring_state['last_tweet_ids'] = {}

@app.route('/')
def index():
    """
    Main page with sidebar
    """
    prefs = load_preferences()
    history = load_history()
    folders = get_all_download_folders()
    users = load_users_list()

    return render_template('index_enhanced.html',
                         preferences=prefs,
                         history=history[:10],  # Show last 10
                         available_users=users)

@app.route('/api/scrape', methods=['POST'])
def api_scrape():
    """
    Start scraping in background
    """
    global scraping_status

    if scraping_status['is_running']:
        return jsonify({'error': 'Scraping already in progress'}), 400

    data = request.json
    usernames = data.get('usernames', [])
    start_date = data.get('start_date')
    end_date = data.get('end_date')
    max_tweets = data.get('max_tweets', 300)

    if not usernames or not start_date or not end_date:
        return jsonify({'error': 'Missing required fields'}), 400

    # Save preferences
    save_preferences({
        'last_users': usernames,
        'last_date_range': {'start': start_date, 'end': end_date}
    })

    # Start scraping in background thread
    thread = threading.Thread(target=run_scraper_in_background,
                            args=(usernames, start_date, end_date, max_tweets))
    thread.daemon = True
    thread.start()

    return jsonify({'message': 'Scraping started', 'usernames': usernames})

@app.route('/api/scrape_keyword', methods=['POST'])
def api_scrape_keyword():
    """
    Start keyword search scraping in background
    """
    global scraping_status

    if scraping_status['is_running']:
        return jsonify({'error': 'Scraping already in progress'}), 400

    data = request.json
    keyword = data.get('keyword')
    start_date = data.get('start_date')
    end_date = data.get('end_date')
    product = data.get('product', 'Top')  # Top, Latest, or Media
    max_tweets = data.get('max_tweets', 300)

    if not keyword or not start_date or not end_date:
        return jsonify({'error': 'Missing required fields'}), 400

    # Save preferences
    save_preferences({
        'last_keyword': keyword,
        'last_product': product,
        'last_date_range': {'start': start_date, 'end': end_date}
    })

    # Start keyword scraping in background thread
    def run_keyword_scraper():
        global scraping_status

        async def scrape_keyword():
            global scraping_status

            scraping_status['is_running'] = True
            scraping_status['current_user'] = f"Keyword: {keyword}"
            scraping_status['message'] = f'Searching for "{keyword}"...'
            scraping_status['progress'] = 50

            try:
                await search_tweets_by_keyword(keyword, start_date, end_date, product, max_tweets)

                scraping_status['completed_users'] = [keyword]

                # Save to history
                save_history({
                    'keyword': keyword,
                    'product': product,
                    'start_date': start_date,
                    'end_date': end_date,
                    'timestamp': datetime.now().isoformat(),
                    'status': 'success',
                    'type': 'keyword'
                })

            except Exception as e:
                print(f"Error searching keyword {keyword}: {e}")
                save_history({
                    'keyword': keyword,
                    'product': product,
                    'start_date': start_date,
                    'end_date': end_date,
                    'timestamp': datetime.now().isoformat(),
                    'status': 'error',
                    'error': str(e),
                    'type': 'keyword'
                })

            scraping_status['is_running'] = False
            scraping_status['current_user'] = None
            scraping_status['message'] = f'✓ Completed search for "{keyword}"'
            scraping_status['progress'] = 100

        # Run in new event loop
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(scrape_keyword())
        loop.close()

    thread = threading.Thread(target=run_keyword_scraper)
    thread.daemon = True
    thread.start()

    return jsonify({'message': 'Keyword search started', 'keyword': keyword})

@app.route('/api/status')
def api_status():
    """
    Get scraping status
    """
    return jsonify(scraping_status)

@app.route('/api/monitoring/status')
def api_monitoring_status():
    """
    Get monitoring status
    """
    return jsonify({
        'is_active': monitoring_state['is_active'],
        'users': monitoring_state['users'],
        'last_check': monitoring_state['last_check'],
        'new_tweets_count': monitoring_state['new_tweets_count']
    })

@app.route('/api/monitoring/start', methods=['POST'])
def api_monitoring_start():
    """
    Manually start monitoring
    """
    data = request.json
    usernames = data.get('usernames', [])
    start_date = data.get('start_date')
    end_date = data.get('end_date')

    if not usernames or not start_date or not end_date:
        return jsonify({'error': 'Missing required fields'}), 400

    start_monitoring(usernames, start_date, end_date)

    return jsonify({
        'message': 'Monitoring started',
        'users': usernames
    })

@app.route('/api/monitoring/stop', methods=['POST'])
def api_monitoring_stop():
    """
    Stop monitoring
    """
    stop_monitoring()

    return jsonify({'message': 'Monitoring stopped'})

@app.route('/api/monitoring/clear_notifications', methods=['POST'])
def api_monitoring_clear_notifications():
    """
    Clear new tweet notification badges
    """
    global monitoring_state

    data = request.json
    username = data.get('username')

    if username:
        monitoring_state['new_tweets_count'][username] = 0
    else:
        # Clear all
        monitoring_state['new_tweets_count'] = {u: 0 for u in monitoring_state['users']}

    return jsonify({'message': 'Notifications cleared'})

@app.route('/api/users', methods=['GET'])
def api_get_users():
    """
    Get list of users
    """
    users = load_users_list()
    return jsonify({'users': users})

@app.route('/api/users/add', methods=['POST'])
def api_add_user():
    """
    Add a new user to the list
    """
    data = request.json
    username = data.get('username', '').strip()

    if not username:
        return jsonify({'error': 'Username is required'}), 400

    # Remove @ if present
    if username.startswith('@'):
        username = username[1:]

    users = load_users_list()

    if username in users:
        return jsonify({'error': 'User already exists'}), 400

    users.append(username)
    save_users_list(users)

    return jsonify({
        'message': f'User @{username} added successfully',
        'users': users
    })

@app.route('/api/users/remove', methods=['POST'])
def api_remove_user():
    """
    Remove a user from the list
    """
    data = request.json
    username = data.get('username', '').strip()

    if not username:
        return jsonify({'error': 'Username is required'}), 400

    users = load_users_list()

    if username not in users:
        return jsonify({'error': 'User not found'}), 404

    users.remove(username)
    save_users_list(users)

    return jsonify({
        'message': f'User @{username} removed successfully',
        'users': users
    })

@app.route('/api/tweets')
def api_tweets():
    """
    Get tweets for selected users or keyword
    """
    # Check if it's a keyword search or user search
    keyword = request.args.get('keyword', '').strip()

    if keyword:
        # Load tweets from keyword search
        tweets = load_tweets_from_keyword(keyword)
        return jsonify({
            'tweets': tweets,
            'count': len(tweets),
            'keyword': keyword,
            'type': 'keyword'
        })
    else:
        # Load tweets from users
        usernames = request.args.get('usernames', '').split(',')
        usernames = [u.strip() for u in usernames if u.strip()]

        if not usernames:
            # Return all tweets
            all_folders = get_all_download_folders()
            usernames = [f['username'] for f in all_folders if f['type'] == 'user']

        tweets = load_tweets_from_multiple_users(usernames)

        return jsonify({
            'tweets': tweets,
            'count': len(tweets),
            'usernames': usernames,
            'type': 'user'
        })

@app.route('/api/history')
def api_history():
    """
    Get scraping history
    """
    history = load_history()
    return jsonify({'history': history})

@app.route('/api/preferences', methods=['GET', 'POST'])
def api_preferences():
    """
    Get or update preferences
    """
    if request.method == 'POST':
        prefs = request.json
        save_preferences(prefs)
        return jsonify({'message': 'Preferences saved'})
    else:
        return jsonify(load_preferences())

@app.route('/media/<folder>/<path:filename>')
def serve_media(folder, filename):
    """
    Serve media files
    """
    media_path = os.path.join(folder, 'media_tweets')
    return send_from_directory(media_path, filename)

if __name__ == '__main__':
    print("\n" + "="*60)
    print("🚀 Enhanced Twitter Feed Viewer")
    print("="*60)
    print("\n✨ Features:")
    print("  • Multi-user scraping")
    print("  • Background processing")
    print("  • Merged chronological feed")
    print("  • Scraping history & preferences")
    print("\n🌐 Starting web server...")
    print("📱 Open: http://localhost:5000")
    print("\nPress Ctrl+C to stop")
    print("="*60 + "\n")

    app.run(debug=True, host='0.0.0.0', port=5000, threaded=True)
