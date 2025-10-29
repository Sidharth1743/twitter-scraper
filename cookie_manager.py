import asyncio
from twikit import Client
import os
import json
from datetime import datetime
import browser_cookie3

class TwitterCookieManager:
    """
    Manages Twitter authentication cookies with automatic refresh
    Extracts cookies from your browser automatically (Chrome, Firefox, Edge, etc.)
    """

    def __init__(self, cookies_file='cookies.json', credentials_file='credentials.json', browser=None):
        self.cookies_file = cookies_file
        self.credentials_file = credentials_file
        self.browser = browser  # None = auto-detect, or specify: 'chrome', 'firefox', 'edge', etc.
        self.client = Client('en-US')

    def _load_credentials(self):
        """Load Twitter credentials from file"""
        if not os.path.exists(self.credentials_file):
            raise FileNotFoundError(
                f"Credentials file not found: {self.credentials_file}\n"
                f"Please create {self.credentials_file} with your Twitter credentials:\n"
                f'{{\n'
                f'  "username": "your_username",\n'
                f'  "email": "your_email@example.com",\n'
                f'  "password": "your_password"\n'
                f'}}'
            )

        with open(self.credentials_file, 'r') as f:
            creds = json.load(f)

        required = ['username', 'email', 'password']
        missing = [k for k in required if k not in creds]
        if missing:
            raise ValueError(f"Missing required credentials: {', '.join(missing)}")

        return creds

    def cookies_exist(self):
        """Check if cookies file exists"""
        return os.path.exists(self.cookies_file)

    def cookies_valid(self):
        """
        Check if cookies are still valid
        Returns True if cookies exist and are loaded successfully
        """
        if not self.cookies_exist():
            return False

        try:
            self.client.load_cookies(self.cookies_file)
            return True
        except Exception as e:
            print(f"⚠️  Cookies invalid or corrupted: {e}")
            return False

    def extract_cookies_from_browser(self):
        """
        Extract Twitter cookies from your browser
        Supports Chrome, Firefox, Edge, Safari, etc.

        Returns:
            bool: True if cookies were found and saved, False otherwise
        """
        print("🌐 Extracting cookies from browser...")

        try:
            # Get cookies from browser (auto-detects Chrome, Firefox, etc.)
            if self.browser == 'chrome':
                cookie_jar = browser_cookie3.chrome(domain_name='x.com')
            elif self.browser == 'firefox':
                cookie_jar = browser_cookie3.firefox(domain_name='x.com')
            elif self.browser == 'edge':
                cookie_jar = browser_cookie3.edge(domain_name='x.com')
            else:
                # Auto-detect browser
                cookie_jar = browser_cookie3.load(domain_name='x.com')

            # Convert to dictionary format
            cookies_dict = {}
            required_cookies = ['auth_token', 'ct0']

            for cookie in cookie_jar:
                if cookie.name in required_cookies:
                    cookies_dict[cookie.name] = cookie.value

            # Check if we got the required cookies
            missing = [c for c in required_cookies if c not in cookies_dict]
            if missing:
                print(f"⚠️  Missing required cookies: {', '.join(missing)}")
                print("   Make sure you're logged in to Twitter in your browser!")
                return False

            # Save ONLY auth_token and ct0 in simple dict format
            # Format: {"auth_token": "value", "ct0": "value"}
            simple_cookies = {
                'auth_token': cookies_dict['auth_token'],
                'ct0': cookies_dict['ct0']
            }

            with open(self.cookies_file, 'w') as f:
                json.dump(simple_cookies, f, indent=2)

            print(f"✓ Cookies extracted and saved to {self.cookies_file}")
            print(f"✓ Found cookies: {', '.join(simple_cookies.keys())}")

            return True

        except Exception as e:
            print(f"❌ Failed to extract cookies from browser: {e}")
            print("   Make sure:")
            print("   1. You're logged in to Twitter/X in your browser")
            print("   2. Your browser is closed (some browsers lock the cookie database)")
            return False

    async def login_and_save_cookies(self):
        """
        Login to Twitter using credentials and save cookies
        """
        print("🔐 Logging in to Twitter...")

        creds = self._load_credentials()

        try:
            # Login using twikit's built-in method
            await self.client.login(
                auth_info_1=creds['username'],
                auth_info_2=creds['email'],
                password=creds['password']
            )

            # Save cookies to file
            self.client.save_cookies(self.cookies_file)

            print(f"✓ Login successful! Cookies saved to {self.cookies_file}")
            print(f"✓ Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

            return True

        except Exception as e:
            print(f"❌ Login failed: {e}")
            return False

    async def get_authenticated_client(self):
        """
        Get an authenticated Twitter client
        Auto-refreshes cookies if they're expired or invalid
        Tries browser extraction first, then falls back to manual login

        Returns:
            Client: Authenticated twikit Client
        """
        # Try to load existing cookies first
        if self.cookies_valid():
            print("✓ Using existing valid cookies")
            return self.client

        # Cookies don't exist or are invalid - try browser extraction
        print("⚠️  Cookies missing or expired - attempting browser extraction...")
        success = self.extract_cookies_from_browser()

        if success:
            # Try loading the extracted cookies
            if self.cookies_valid():
                print("✓ Successfully authenticated using browser cookies")
                return self.client

        # Browser extraction failed - try manual login (if credentials exist)
        if os.path.exists(self.credentials_file):
            print("⚠️  Browser extraction failed - attempting manual login...")
            success = await self.login_and_save_cookies()
            if success:
                return self.client

        raise Exception(
            "Failed to authenticate with Twitter.\n"
            "Please make sure:\n"
            "1. You're logged in to Twitter/X in your browser, OR\n"
            "2. You have valid credentials in credentials.json"
        )

        return self.client

    async def refresh_cookies_if_needed(self, error_message=None):
        """
        Check if error indicates expired session and refresh if needed
        Tries browser extraction first, then manual login

        Args:
            error_message: Error message from API call

        Returns:
            Client: Refreshed authenticated client or None if refresh failed
        """
        # Common error indicators for expired sessions
        expired_indicators = [
            'unauthorized',
            'authentication',
            'forbidden',
            'invalid credentials',
            'token',
            'session'
        ]

        if error_message:
            error_lower = str(error_message).lower()
            needs_refresh = any(indicator in error_lower for indicator in expired_indicators)

            if needs_refresh:
                print("\n⚠️  Session appears to be expired. Refreshing cookies...")

                # Try browser extraction first
                success = self.extract_cookies_from_browser()
                if success and self.cookies_valid():
                    print("✓ Cookies refreshed from browser!")
                    return self.client

                # Fall back to manual login
                if os.path.exists(self.credentials_file):
                    success = await self.login_and_save_cookies()
                    if success:
                        print("✓ Cookies refreshed via login!")
                        return self.client

                print("❌ Failed to refresh cookies")
                return None

        return None


async def test_connection():
    """Test the cookie manager"""
    manager = TwitterCookieManager(browser='chrome')

    try:
        # Get authenticated client (will auto-login if needed)
        client = await manager.get_authenticated_client()

        # Test by fetching a user
        print("\n🧪 Testing connection...")
        user = await client.get_user_by_screen_name('twitter')
        print(f"✓ Connection test successful! Fetched: @{user.screen_name}")

    except Exception as e:
        print(f"❌ Test failed: {e}")


if __name__ == '__main__':
    # Run test
    asyncio.run(test_connection())
