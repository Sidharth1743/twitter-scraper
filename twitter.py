import asyncio
from twikit import Client
import os
from datetime import datetime, timedelta
import json

async def download_tweets_and_media(screen_name, start_date, end_date, max_tweets=300):
    """
    Download BOTH media AND text tweets within a date range
    For retweets, check media in the ORIGINAL tweet
    Saves BOTH original author text AND retweet user text
    
    Args:
        screen_name: Twitter username (without @)
        start_date: Start date as string 'YYYY-MM-DD'
        end_date: End date as string 'YYYY-MM-DD'
        max_tweets: Maximum tweets to fetch
    """
    client = Client('en-US')
    client.load_cookies('cookies.json')
    
    # Convert string dates to datetime
    if isinstance(start_date, str):
        start_date = datetime.strptime(start_date, '%Y-%m-%d')
    if isinstance(end_date, str):
        end_date = datetime.strptime(end_date, '%Y-%m-%d')
    
    user = await client.get_user_by_screen_name(screen_name)
    print(f"📅 Fetching tweets from @{screen_name}")
    print(f"Date range: {start_date.date()} to {end_date.date()}\n")
    
    # Create directories
    download_dir = f'{screen_name}_media_{start_date.strftime("%Y%m%d")}_to_{end_date.strftime("%Y%m%d")}'
    text_dir = f'{download_dir}/text_tweets'
    media_dir = f'{download_dir}/media_tweets'
    os.makedirs(text_dir, exist_ok=True)
    os.makedirs(media_dir, exist_ok=True)
    
    # Fetch tweets with pagination
    all_tweets = []
    tweets = await client.get_user_tweets(user.id, 'Tweets', count=40)
    all_tweets.extend(tweets)
    
    print(f"Fetching tweets...")
    
    # Keep fetching until we reach max_tweets
    while len(all_tweets) < max_tweets:
        try:
            more_tweets = await tweets.next()
            if not more_tweets:
                break
            
            all_tweets.extend(more_tweets)
            tweets = more_tweets
            
            print(f"  Fetched {len(all_tweets)} tweets so far...")
        except Exception as e:
            print(f"Pagination stopped: {e}")
            break
    
    print(f"\nProcessing {len(all_tweets)} tweets...\n")
    
    # Filter tweets by date range (ALL tweets, both with and without media)
    filtered_tweets = []
    for tweet in all_tweets:
        try:
            if hasattr(tweet, 'created_at_datetime') and tweet.created_at_datetime:
                tweet_date = tweet.created_at_datetime
                # Remove timezone for comparison
                if tweet_date.tzinfo is not None:
                    tweet_date = tweet_date.replace(tzinfo=None)
                
                # Include ALL tweets in date range (media or text)
                if start_date <= tweet_date <= end_date:
                    filtered_tweets.append(tweet)
        except Exception as e:
            print(f"Error processing tweet: {e}")
            continue
    
    print(f"✓ Found {len(filtered_tweets)} tweets in date range\n")
    
    if len(filtered_tweets) == 0:
        print("❌ No tweets found in this date range!")
        return
    
    # Statistics
    stats = {
        'original_with_media': 0,
        'original_text_only': 0,
        'retweet_with_media': 0,
        'retweet_text_only': 0,
        'photos': 0,
        'videos': 0,
        'gifs': 0,
        'total_text_tweets': 0
    }
    
    # Data for JSON export
    tweets_data = []
    
    # Process each tweet
    for tweet_num, tweet in enumerate(filtered_tweets, 1):
        is_retweet = hasattr(tweet, 'retweeted_tweet') and tweet.retweeted_tweet is not None
        
        # For retweets, check media in the ORIGINAL tweet, not the retweet wrapper
        if is_retweet:
            media_to_check = tweet.retweeted_tweet.media if hasattr(tweet.retweeted_tweet, 'media') else None
        else:
            media_to_check = tweet.media if hasattr(tweet, 'media') else None
        
        has_media = media_to_check and len(media_to_check) > 0
        
        tweet_type = "🔁 RETWEET" if is_retweet else "📝 ORIGINAL"
        media_status = "📸 WITH MEDIA" if has_media else "📄 TEXT ONLY"
        
        print(f"[{tweet_num}/{len(filtered_tweets)}] {tweet_type} | {media_status}")
        
        tweet_date = tweet.created_at_datetime if hasattr(tweet, 'created_at_datetime') else "N/A"
        print(f"Posted: {tweet_date}")
        
        # Prepare tweet data
        tweet_info = {
            'id': tweet.id,
            'type': 'RETWEET' if is_retweet else 'ORIGINAL',
            'date': str(tweet_date),
            'text': tweet.text[:200],
            'has_media': has_media,
            'media_files': []
        }
        
        # Handle retweets
        if is_retweet:
            original = tweet.retweeted_tweet
            print(f"Original by: @{original.user.screen_name}")
            print(f"Retweet by: @{screen_name}")
            print(f"Original text: {original.text[:80]}...")
            
            tweet_info['original_author'] = original.user.screen_name
            tweet_info['original_text'] = original.text[:200]
            tweet_info['retweet_author'] = screen_name
            tweet_info['retweet_text'] = tweet.text[:200]
            
            if has_media:
                stats['retweet_with_media'] += 1
            else:
                stats['retweet_text_only'] += 1
        else:
            print(f"Text: {tweet.text[:80]}...")
            
            if has_media:
                stats['original_with_media'] += 1
            else:
                stats['original_text_only'] += 1
        
        # Download media (from original tweet if retweet)
        if has_media and media_to_check:
            for i, media in enumerate(media_to_check):
                try:
                    prefix = 'RT_' if is_retweet else 'OG_'
                    filename = f'{prefix}{tweet.id}_media_{i}'
                    
                    if media.type == 'photo':
                        filepath = f'{media_dir}/{filename}.jpg'
                        await media.download(filepath)
                        print(f"  ✓ Photo: {filename}.jpg")
                        stats['photos'] += 1
                        tweet_info['media_files'].append({'type': 'photo', 'file': f"{filename}.jpg"})
                        
                    elif media.type == 'animated_gif':
                        filepath = f'{media_dir}/{filename}.mp4'
                        await media.streams[-1].download(filepath)
                        print(f"  ✓ GIF: {filename}.mp4")
                        stats['gifs'] += 1
                        tweet_info['media_files'].append({'type': 'gif', 'file': f"{filename}.mp4"})
                        
                    elif media.type == 'video':
                        filepath = f'{media_dir}/{filename}.mp4'
                        await media.streams[-1].download(filepath)
                        print(f"  ✓ Video: {filename}.mp4")
                        stats['videos'] += 1
                        tweet_info['media_files'].append({'type': 'video', 'file': f"{filename}.mp4"})
                except Exception as e:
                    print(f"  ✗ Error downloading media: {e}")
        
        # Save text-only tweets to file
        if not has_media:
            text_filename = f'{text_dir}/{tweet.id}.txt'
            with open(text_filename, 'w', encoding='utf-8') as f:
                if is_retweet:
                    original = tweet.retweeted_tweet
                    f.write("="*70 + "\n")
                    f.write("[RETWEET]\n")
                    f.write("="*70 + "\n\n")
                    
                    f.write("ORIGINAL TWEET:\n")
                    f.write("-"*70 + "\n")
                    f.write(f"Author: @{original.user.screen_name}\n")
                    f.write(f"Posted: {original.created_at_datetime if hasattr(original, 'created_at_datetime') else 'N/A'}\n")
                    f.write(f"Text:\n{original.text}\n\n")
                    
                    f.write("="*70 + "\n\n")
                    
                    f.write("RETWEET:\n")
                    f.write("-"*70 + "\n")
                    f.write(f"Retweeted by: @{screen_name}\n")
                    f.write(f"Date: {tweet_date}\n")
                    f.write(f"Text:\n{tweet.text}\n")
                else:
                    f.write("="*70 + "\n")
                    f.write("[ORIGINAL TWEET]\n")
                    f.write("="*70 + "\n\n")
                    f.write(f"Author: @{screen_name}\n")
                    f.write(f"Date: {tweet_date}\n")
                    f.write(f"Text:\n{tweet.text}\n")
            
            print(f"  ✓ Text saved: {tweet.id}.txt")
            stats['total_text_tweets'] += 1
        
        # Also save media tweets text to file
        if has_media:
            text_filename = f'{text_dir}/{tweet.id}_WITH_MEDIA.txt'
            with open(text_filename, 'w', encoding='utf-8') as f:
                if is_retweet:
                    original = tweet.retweeted_tweet
                    f.write("="*70 + "\n")
                    f.write("[RETWEET WITH MEDIA]\n")
                    f.write("="*70 + "\n\n")
                    
                    f.write("ORIGINAL TWEET:\n")
                    f.write("-"*70 + "\n")
                    f.write(f"Author: @{original.user.screen_name}\n")
                    f.write(f"Posted: {original.created_at_datetime if hasattr(original, 'created_at_datetime') else 'N/A'}\n")
                    f.write(f"Text:\n{original.text}\n\n")
                    
                    f.write("="*70 + "\n\n")
                    
                    f.write("RETWEET:\n")
                    f.write("-"*70 + "\n")
                    f.write(f"Retweeted by: @{screen_name}\n")
                    f.write(f"Date: {tweet_date}\n")
                    f.write(f"Text:\n{tweet.text}\n")
                else:
                    f.write("="*70 + "\n")
                    f.write("[ORIGINAL TWEET WITH MEDIA]\n")
                    f.write("="*70 + "\n\n")
                    f.write(f"Author: @{screen_name}\n")
                    f.write(f"Date: {tweet_date}\n")
                    f.write(f"Text:\n{tweet.text}\n")
            
            print(f"  ✓ Text saved: {tweet.id}_WITH_MEDIA.txt")
        
        tweets_data.append(tweet_info)
        print()
    
    # Save JSON index
    json_file = f'{download_dir}/tweets_index.json'
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(tweets_data, f, indent=2, ensure_ascii=False)
    print(f"✓ Index saved: tweets_index.json\n")
    
    # Summary
    print("="*60)
    print("📊 DOWNLOAD SUMMARY")
    print("="*60)
    print(f"Date Range:              {start_date.date()} to {end_date.date()}")
    print(f"\n📝 TEXT TWEETS:")
    print(f"  Original (text only):  {stats['original_text_only']}")
    print(f"  Retweets (text only):  {stats['retweet_text_only']}")
    print(f"  Total text saved:      {stats['total_text_tweets']}")
    print(f"\n🎬 MEDIA TWEETS:")
    print(f"  Original (with media): {stats['original_with_media']}")
    print(f"  Retweets (with media): {stats['retweet_with_media']}")
    print(f"---")
    print(f"  Photos:                {stats['photos']}")
    print(f"  Videos:                {stats['videos']}")
    print(f"  GIFs:                  {stats['gifs']}")
    print(f"  Total media items:     {stats['photos'] + stats['videos'] + stats['gifs']}")
    print(f"\n📁 DIRECTORY STRUCTURE:")
    print(f"  {download_dir}/")
    print(f"  ├── media_tweets/        (all downloaded media files)")
    print(f"  ├── text_tweets/         (all text content + media text)")
    print(f"  └── tweets_index.json    (searchable JSON index)")

async def search_tweets_by_keyword(keyword, start_date, end_date, product='Top', max_tweets=300):
    """
    Search tweets by keyword across all Twitter and download with media

    Args:
        keyword: Search query string (e.g., "AI", "python programming")
        start_date: Start date as string 'YYYY-MM-DD'
        end_date: End date as string 'YYYY-MM-DD'
        product: Search type - 'Top', 'Latest', or 'Media'
        max_tweets: Maximum tweets to fetch
    """
    client = Client('en-US')
    client.load_cookies('cookies.json')

    # Convert string dates to datetime
    if isinstance(start_date, str):
        start_date = datetime.strptime(start_date, '%Y-%m-%d')
    if isinstance(end_date, str):
        end_date = datetime.strptime(end_date, '%Y-%m-%d')

    print(f"🔍 Searching tweets for keyword: '{keyword}'")
    print(f"Search type: {product}")
    print(f"Date range: {start_date.date()} to {end_date.date()}\n")

    # Create directories
    # Sanitize keyword for folder name
    safe_keyword = "".join(c for c in keyword if c.isalnum() or c in (' ', '-', '_')).strip()
    safe_keyword = safe_keyword.replace(' ', '_')[:50]  # Limit length

    download_dir = f'keyword_{safe_keyword}_{start_date.strftime("%Y%m%d")}_to_{end_date.strftime("%Y%m%d")}'
    text_dir = f'{download_dir}/text_tweets'
    media_dir = f'{download_dir}/media_tweets'
    os.makedirs(text_dir, exist_ok=True)
    os.makedirs(media_dir, exist_ok=True)

    # Search tweets with pagination
    all_tweets = []
    tweets = await client.search_tweet(keyword, product, count=20)
    all_tweets.extend(tweets)

    print(f"Searching tweets...")

    # Keep fetching until we reach max_tweets
    while len(all_tweets) < max_tweets:
        try:
            more_tweets = await tweets.next()
            if not more_tweets:
                break

            all_tweets.extend(more_tweets)
            tweets = more_tweets

            print(f"  Found {len(all_tweets)} tweets so far...")
        except Exception as e:
            print(f"Search pagination stopped: {e}")
            break

    print(f"\nProcessing {len(all_tweets)} tweets...\n")

    # Filter tweets by date range
    filtered_tweets = []
    for tweet in all_tweets:
        try:
            if hasattr(tweet, 'created_at_datetime') and tweet.created_at_datetime:
                tweet_date = tweet.created_at_datetime
                # Remove timezone for comparison
                if tweet_date.tzinfo is not None:
                    tweet_date = tweet_date.replace(tzinfo=None)

                # Include tweets in date range
                if start_date <= tweet_date <= end_date:
                    filtered_tweets.append(tweet)
        except Exception as e:
            print(f"Error processing tweet: {e}")
            continue

    print(f"✓ Found {len(filtered_tweets)} tweets in date range\n")

    if len(filtered_tweets) == 0:
        print("❌ No tweets found matching criteria!")
        return

    # Statistics
    stats = {
        'original_with_media': 0,
        'original_text_only': 0,
        'retweet_with_media': 0,
        'retweet_text_only': 0,
        'photos': 0,
        'videos': 0,
        'gifs': 0,
        'total_text_tweets': 0
    }

    # Data for JSON export
    tweets_data = []

    # Process each tweet (same logic as download_tweets_and_media)
    for tweet_num, tweet in enumerate(filtered_tweets, 1):
        is_retweet = hasattr(tweet, 'retweeted_tweet') and tweet.retweeted_tweet is not None

        # For retweets, check media in the ORIGINAL tweet
        if is_retweet:
            media_to_check = tweet.retweeted_tweet.media if hasattr(tweet.retweeted_tweet, 'media') else None
        else:
            media_to_check = tweet.media if hasattr(tweet, 'media') else None

        has_media = media_to_check and len(media_to_check) > 0

        tweet_type = "🔁 RETWEET" if is_retweet else "📝 ORIGINAL"
        media_status = "📸 WITH MEDIA" if has_media else "📄 TEXT ONLY"

        print(f"[{tweet_num}/{len(filtered_tweets)}] {tweet_type} | {media_status}")

        tweet_date = tweet.created_at_datetime if hasattr(tweet, 'created_at_datetime') else "N/A"
        print(f"Posted: {tweet_date}")

        # Prepare tweet data
        tweet_info = {
            'id': tweet.id,
            'type': 'RETWEET' if is_retweet else 'ORIGINAL',
            'date': str(tweet_date),
            'text': tweet.text[:200],
            'has_media': has_media,
            'media_files': [],
            'search_keyword': keyword  # Add keyword info
        }

        # Handle retweets
        if is_retweet:
            original = tweet.retweeted_tweet
            print(f"Original by: @{original.user.screen_name}")
            print(f"Original text: {original.text[:80]}...")

            tweet_info['original_author'] = original.user.screen_name
            tweet_info['original_text'] = original.text[:200]
            tweet_info['retweet_author'] = tweet.user.screen_name if hasattr(tweet, 'user') else 'Unknown'
            tweet_info['retweet_text'] = tweet.text[:200]

            if has_media:
                stats['retweet_with_media'] += 1
            else:
                stats['retweet_text_only'] += 1
        else:
            author = tweet.user.screen_name if hasattr(tweet, 'user') else 'Unknown'
            print(f"By: @{author}")
            print(f"Text: {tweet.text[:80]}...")

            tweet_info['original_author'] = author

            if has_media:
                stats['original_with_media'] += 1
            else:
                stats['original_text_only'] += 1

        # Download media (same as before - downloads photos, videos, GIFs)
        if has_media and media_to_check:
            for i, media in enumerate(media_to_check):
                try:
                    prefix = 'RT_' if is_retweet else 'OG_'
                    filename = f'{prefix}{tweet.id}_media_{i}'

                    if media.type == 'photo':
                        filepath = f'{media_dir}/{filename}.jpg'
                        await media.download(filepath)
                        print(f"  ✓ Photo: {filename}.jpg")
                        stats['photos'] += 1
                        tweet_info['media_files'].append({'type': 'photo', 'file': f"{filename}.jpg"})

                    elif media.type == 'animated_gif':
                        filepath = f'{media_dir}/{filename}.mp4'
                        await media.streams[-1].download(filepath)
                        print(f"  ✓ GIF: {filename}.mp4")
                        stats['gifs'] += 1
                        tweet_info['media_files'].append({'type': 'gif', 'file': f"{filename}.mp4"})

                    elif media.type == 'video':
                        filepath = f'{media_dir}/{filename}.mp4'
                        await media.streams[-1].download(filepath)
                        print(f"  ✓ Video: {filename}.mp4")
                        stats['videos'] += 1
                        tweet_info['media_files'].append({'type': 'video', 'file': f"{filename}.mp4"})
                except Exception as e:
                    print(f"  ✗ Error downloading media: {e}")

        # Save text content to files (same as before)
        if not has_media:
            text_filename = f'{text_dir}/{tweet.id}.txt'
            with open(text_filename, 'w', encoding='utf-8') as f:
                if is_retweet:
                    original = tweet.retweeted_tweet
                    f.write("="*70 + "\n")
                    f.write(f"[KEYWORD SEARCH: {keyword}]\n")
                    f.write("[RETWEET]\n")
                    f.write("="*70 + "\n\n")

                    f.write("ORIGINAL TWEET:\n")
                    f.write("-"*70 + "\n")
                    f.write(f"Author: @{original.user.screen_name}\n")
                    f.write(f"Posted: {original.created_at_datetime if hasattr(original, 'created_at_datetime') else 'N/A'}\n")
                    f.write(f"Text:\n{original.text}\n\n")

                    f.write("="*70 + "\n\n")

                    f.write("RETWEET:\n")
                    f.write("-"*70 + "\n")
                    f.write(f"Retweeted by: @{tweet.user.screen_name if hasattr(tweet, 'user') else 'Unknown'}\n")
                    f.write(f"Date: {tweet_date}\n")
                    f.write(f"Text:\n{tweet.text}\n")
                else:
                    f.write("="*70 + "\n")
                    f.write(f"[KEYWORD SEARCH: {keyword}]\n")
                    f.write("[ORIGINAL TWEET]\n")
                    f.write("="*70 + "\n\n")
                    author = tweet.user.screen_name if hasattr(tweet, 'user') else 'Unknown'
                    f.write(f"Author: @{author}\n")
                    f.write(f"Date: {tweet_date}\n")
                    f.write(f"Text:\n{tweet.text}\n")

            print(f"  ✓ Text saved: {tweet.id}.txt")
            stats['total_text_tweets'] += 1

        # Save media tweet text
        if has_media:
            text_filename = f'{text_dir}/{tweet.id}_WITH_MEDIA.txt'
            with open(text_filename, 'w', encoding='utf-8') as f:
                if is_retweet:
                    original = tweet.retweeted_tweet
                    f.write("="*70 + "\n")
                    f.write(f"[KEYWORD SEARCH: {keyword}]\n")
                    f.write("[RETWEET WITH MEDIA]\n")
                    f.write("="*70 + "\n\n")

                    f.write("ORIGINAL TWEET:\n")
                    f.write("-"*70 + "\n")
                    f.write(f"Author: @{original.user.screen_name}\n")
                    f.write(f"Posted: {original.created_at_datetime if hasattr(original, 'created_at_datetime') else 'N/A'}\n")
                    f.write(f"Text:\n{original.text}\n\n")

                    f.write("="*70 + "\n\n")

                    f.write("RETWEET:\n")
                    f.write("-"*70 + "\n")
                    f.write(f"Retweeted by: @{tweet.user.screen_name if hasattr(tweet, 'user') else 'Unknown'}\n")
                    f.write(f"Date: {tweet_date}\n")
                    f.write(f"Text:\n{tweet.text}\n")
                else:
                    f.write("="*70 + "\n")
                    f.write(f"[KEYWORD SEARCH: {keyword}]\n")
                    f.write("[ORIGINAL TWEET WITH MEDIA]\n")
                    f.write("="*70 + "\n\n")
                    author = tweet.user.screen_name if hasattr(tweet, 'user') else 'Unknown'
                    f.write(f"Author: @{author}\n")
                    f.write(f"Date: {tweet_date}\n")
                    f.write(f"Text:\n{tweet.text}\n")

            print(f"  ✓ Text saved: {tweet.id}_WITH_MEDIA.txt")

        tweets_data.append(tweet_info)
        print()

    # Save JSON index
    json_file = f'{download_dir}/tweets_index.json'
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(tweets_data, f, indent=2, ensure_ascii=False)
    print(f"✓ Index saved: tweets_index.json\n")

    # Summary
    print("="*60)
    print("📊 KEYWORD SEARCH SUMMARY")
    print("="*60)
    print(f"Keyword:                 '{keyword}'")
    print(f"Search Type:             {product}")
    print(f"Date Range:              {start_date.date()} to {end_date.date()}")
    print(f"\n📝 TEXT TWEETS:")
    print(f"  Original (text only):  {stats['original_text_only']}")
    print(f"  Retweets (text only):  {stats['retweet_text_only']}")
    print(f"  Total text saved:      {stats['total_text_tweets']}")
    print(f"\n🎬 MEDIA TWEETS:")
    print(f"  Original (with media): {stats['original_with_media']}")
    print(f"  Retweets (with media): {stats['retweet_with_media']}")
    print(f"---")
    print(f"  Photos:                {stats['photos']}")
    print(f"  Videos:                {stats['videos']}")
    print(f"  GIFs:                  {stats['gifs']}")
    print(f"  Total media items:     {stats['photos'] + stats['videos'] + stats['gifs']}")
    print(f"\n📁 DIRECTORY STRUCTURE:")
    print(f"  {download_dir}/")
    print(f"  ├── media_tweets/        (all downloaded media files)")
    print(f"  ├── text_tweets/         (all text content)")
    print(f"  └── tweets_index.json    (searchable JSON index)")

async def check_new_tweets_for_user(screen_name, last_tweet_id, start_date, end_date, max_new_tweets=20):
    """
    Check for new tweets from a user and download them
    Appends new tweets to existing folder

    Args:
        screen_name: Twitter username
        last_tweet_id: ID of the last known tweet
        start_date: Start date string 'YYYY-MM-DD'
        end_date: End date string 'YYYY-MM-DD'
        max_new_tweets: Maximum new tweets to fetch

    Returns:
        List of new tweet data dictionaries
    """
    client = Client('en-US')
    client.load_cookies('cookies.json')

    # Convert dates
    if isinstance(start_date, str):
        start_date = datetime.strptime(start_date, '%Y-%m-%d')
    if isinstance(end_date, str):
        end_date = datetime.strptime(end_date, '%Y-%m-%d')

    try:
        user = await client.get_user_by_screen_name(screen_name)

        # Get recent tweets
        tweets = await client.get_user_tweets(user.id, 'Tweets', count=max_new_tweets)

        # Find existing folder
        import glob
        pattern = f'{screen_name}_media_{start_date.strftime("%Y%m%d")}_to_{end_date.strftime("%Y%m%d")}'
        matching_folders = glob.glob(f'{screen_name}_media_*')

        if not matching_folders:
            print(f"No existing folder found for @{screen_name}")
            return []

        # Use most recent folder
        download_dir = matching_folders[-1]
        text_dir = f'{download_dir}/text_tweets'
        media_dir = f'{download_dir}/media_tweets'
        json_file = f'{download_dir}/tweets_index.json'

        # Load existing tweets
        with open(json_file, 'r', encoding='utf-8') as f:
            existing_tweets = json.load(f)

        # Filter for new tweets only
        new_tweets_data = []
        new_count = 0

        for tweet in tweets:
            # Stop if we reach the last known tweet
            if tweet.id == last_tweet_id:
                break

            # Check if tweet already exists
            if any(t['id'] == tweet.id for t in existing_tweets):
                continue

            # Check date range
            if hasattr(tweet, 'created_at_datetime') and tweet.created_at_datetime:
                tweet_date = tweet.created_at_datetime
                if tweet_date.tzinfo is not None:
                    tweet_date = tweet_date.replace(tzinfo=None)

                if not (start_date <= tweet_date <= end_date):
                    continue

            # Process new tweet (same logic as download_tweets_and_media)
            is_retweet = hasattr(tweet, 'retweeted_tweet') and tweet.retweeted_tweet is not None

            if is_retweet:
                media_to_check = tweet.retweeted_tweet.media if hasattr(tweet.retweeted_tweet, 'media') else None
            else:
                media_to_check = tweet.media if hasattr(tweet, 'media') else None

            has_media = media_to_check and len(media_to_check) > 0

            tweet_date = tweet.created_at_datetime if hasattr(tweet, 'created_at_datetime') else "N/A"

            tweet_info = {
                'id': tweet.id,
                'type': 'RETWEET' if is_retweet else 'ORIGINAL',
                'date': str(tweet_date),
                'text': tweet.text[:200],
                'has_media': has_media,
                'media_files': []
            }

            if is_retweet:
                original = tweet.retweeted_tweet
                tweet_info['original_author'] = original.user.screen_name
                tweet_info['original_text'] = original.text[:200]
                tweet_info['retweet_author'] = screen_name
                tweet_info['retweet_text'] = tweet.text[:200]
            else:
                tweet_info['original_author'] = screen_name

            # Download media
            if has_media and media_to_check:
                for i, media in enumerate(media_to_check):
                    try:
                        prefix = 'RT_' if is_retweet else 'OG_'
                        filename = f'{prefix}{tweet.id}_media_{i}'

                        if media.type == 'photo':
                            filepath = f'{media_dir}/{filename}.jpg'
                            await media.download(filepath)
                            tweet_info['media_files'].append({'type': 'photo', 'file': f"{filename}.jpg"})
                        elif media.type == 'animated_gif':
                            filepath = f'{media_dir}/{filename}.mp4'
                            await media.streams[-1].download(filepath)
                            tweet_info['media_files'].append({'type': 'gif', 'file': f"{filename}.mp4"})
                        elif media.type == 'video':
                            filepath = f'{media_dir}/{filename}.mp4'
                            await media.streams[-1].download(filepath)
                            tweet_info['media_files'].append({'type': 'video', 'file': f"{filename}.mp4"})
                    except Exception as e:
                        print(f"Error downloading media: {e}")

            # Save text files
            if not has_media:
                text_filename = f'{text_dir}/{tweet.id}.txt'
                with open(text_filename, 'w', encoding='utf-8') as f:
                    if is_retweet:
                        original = tweet.retweeted_tweet
                        f.write("="*70 + "\n")
                        f.write("[RETWEET]\n")
                        f.write("="*70 + "\n\n")
                        f.write("ORIGINAL TWEET:\n")
                        f.write("-"*70 + "\n")
                        f.write(f"Author: @{original.user.screen_name}\n")
                        f.write(f"Posted: {original.created_at_datetime if hasattr(original, 'created_at_datetime') else 'N/A'}\n")
                        f.write(f"Text:\n{original.text}\n\n")
                        f.write("="*70 + "\n\n")
                        f.write("RETWEET:\n")
                        f.write("-"*70 + "\n")
                        f.write(f"Retweeted by: @{screen_name}\n")
                        f.write(f"Date: {tweet_date}\n")
                        f.write(f"Text:\n{tweet.text}\n")
                    else:
                        f.write("="*70 + "\n")
                        f.write("[ORIGINAL TWEET]\n")
                        f.write("="*70 + "\n\n")
                        f.write(f"Author: @{screen_name}\n")
                        f.write(f"Date: {tweet_date}\n")
                        f.write(f"Text:\n{tweet.text}\n")

            if has_media:
                text_filename = f'{text_dir}/{tweet.id}_WITH_MEDIA.txt'
                with open(text_filename, 'w', encoding='utf-8') as f:
                    if is_retweet:
                        original = tweet.retweeted_tweet
                        f.write("="*70 + "\n")
                        f.write("[RETWEET WITH MEDIA]\n")
                        f.write("="*70 + "\n\n")
                        f.write("ORIGINAL TWEET:\n")
                        f.write("-"*70 + "\n")
                        f.write(f"Author: @{original.user.screen_name}\n")
                        f.write(f"Posted: {original.created_at_datetime if hasattr(original, 'created_at_datetime') else 'N/A'}\n")
                        f.write(f"Text:\n{original.text}\n\n")
                        f.write("="*70 + "\n\n")
                        f.write("RETWEET:\n")
                        f.write("-"*70 + "\n")
                        f.write(f"Retweeted by: @{screen_name}\n")
                        f.write(f"Date: {tweet_date}\n")
                        f.write(f"Text:\n{tweet.text}\n")
                    else:
                        f.write("="*70 + "\n")
                        f.write("[ORIGINAL TWEET WITH MEDIA]\n")
                        f.write("="*70 + "\n\n")
                        f.write(f"Author: @{screen_name}\n")
                        f.write(f"Date: {tweet_date}\n")
                        f.write(f"Text:\n{tweet.text}\n")

            new_tweets_data.append(tweet_info)
            new_count += 1
            print(f"✓ New tweet from @{screen_name}: {tweet.id}")

        # Append to JSON (prepend to show newest first)
        if new_tweets_data:
            existing_tweets = new_tweets_data + existing_tweets
            with open(json_file, 'w', encoding='utf-8') as f:
                json.dump(existing_tweets, f, indent=2, ensure_ascii=False)

            print(f"✓ Added {new_count} new tweets for @{screen_name}")

        return new_tweets_data

    except Exception as e:
        print(f"Error checking new tweets for @{screen_name}: {e}")
        return []

# Main execution
async def main():
    # Example usage - adjust dates as needed
    await download_tweets_and_media(
        screen_name='challaire',
        start_date='2025-10-20',
        end_date='2025-10-27',
        max_tweets=30
    )

if __name__ == '__main__':
    asyncio.run(main())
