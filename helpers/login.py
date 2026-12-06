#!/usr/bin/env python3
"""
Kite Connect Login Script using kiteconnect library
"""

import json
import sys
from pathlib import Path
from datetime import datetime
from kiteconnect import KiteConnect

def main():
    # Configuration
    API_KEY = "xxx"  # Replace with your API key
    API_SECRET = "xxx"  # Replace with your API secret
    CACHE_DIR = Path("./cache")
    CACHE_FILE = CACHE_DIR / "kite_access_token_cache.json"
    
    # Create cache directory
    CACHE_DIR.mkdir(exist_ok=True)
    
    # Initialize KiteConnect
    kite = KiteConnect(api_key=API_KEY)
    
    # Step 1: Show login URL
    print("\n" + "="*60)
    print("KITE CONNECT LOGIN")
    print("="*60)
    
    login_url = kite.login_url()
    print(f"\n1. Visit this URL to login:\n")
    print(f"   {login_url}")
    print("\n2. After login, copy the 'request_token' from the URL.")
    print("\n" + "-"*60)
    
    # Step 2: Get request token
    request_token = input("\nEnter request token: ").strip()
    
    if not request_token:
        print("Error: No request token provided.")
        sys.exit(1)
    
    # Step 3: Generate session
    print("\nGenerating access token...")
    
    try:
        # Generate session
        data = kite.generate_session(
            request_token=request_token,
            api_secret=API_SECRET
        )
        
        access_token = data["access_token"]
        user_id = data["user_id"]
        
        print("\n" + "="*60)
        print("✅ LOGIN SUCCESSFUL!")
        print("="*60)
        print(f"\nUser ID: {user_id}")
        print(f"Access Token: {access_token}")
        
        # Step 4: Save to cache
        cache_data = {
            "access_token": access_token,
            "user_id": user_id,
            "api_key": API_KEY,
            "timestamp": datetime.now().isoformat(),
            "date": datetime.now().date().isoformat()
        }
        
        with open(CACHE_FILE, 'w') as f:
            json.dump(cache_data, f, indent=2)
        
        print(f"\n✅ Token saved to: {CACHE_FILE}")
        
        # Step 5: Test the token
        print("\nTesting connection...")
        kite.set_access_token(access_token)
        profile = kite.profile()
        
        print(f"✅ Connection successful!")
        print(f"   Welcome, {profile['user_name']}")
        print(f"   Email: {profile['email']}")
        
        print("\n" + "="*60)
        print("Ready to use! Save these credentials securely.")
        print("="*60)
        
    except Exception as e:
        print(f"\n❌ Error: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()
