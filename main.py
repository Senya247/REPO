"""
Zerodha Kite Connect - Nifty50 Option Chain Implied Volatility 3D Visualization

This program:
1. Handles the login flow for Zerodha Kite Connect API
2. Fetches current Nifty50 option chain (calls and puts)
3. Calculates implied volatility using Black-Scholes model
4. Creates a 3D visualization: X=Expiry, Y=Strike, Z=Implied Volatility
"""

import os
import json
from datetime import datetime, timedelta
from pathlib import Path
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d import Axes3D
from kiteconnect import KiteConnect
from scipy.stats import norm
from scipy.optimize import brentq


class KiteConnectHandler:
    """Handler for Zerodha Kite Connect API operations"""
    
    def __init__(self, api_key, api_secret):
        """
        Initialize KiteConnect handler
        
        Args:
            api_key: Your Kite Connect API key
            api_secret: Your Kite Connect API secret
        """
        self.api_key = api_key
        self.api_secret = api_secret
        self.kite = KiteConnect(api_key=api_key)
        self.access_token = None
        self.token_cache_file = Path("kite_access_token_cache.json")
    
    def load_cached_token(self):
        """
        Load access token from cache file if valid
        
        Returns:
            access_token if valid cache exists, None otherwise
        """
        if not self.token_cache_file.exists():
            return None
        
        try:
            with open(self.token_cache_file, 'r') as f:
                cache_data = json.load(f)
            
            cached_token = cache_data.get('access_token')
            cached_date = cache_data.get('cached_date')
            
            if not cached_token or not cached_date:
                return None
            
            # Check if token is from today (tokens expire at end of trading day)
            cached_date_obj = datetime.fromisoformat(cached_date).date()
            today = datetime.now().date()
            
            if cached_date_obj == today:
                print(f"✓ Using cached access token from {cached_date}")
                return cached_token
            else:
                print(f"✗ Cached token expired (date: {cached_date}, today: {today})")
                return None
        except Exception as e:
            print(f"Error loading cached token: {e}")
            return None
    
    def save_token_to_cache(self, access_token):
        """
        Save access token to cache file
        
        Args:
            access_token: Access token to cache
        """
        try:
            cache_data = {
                'access_token': access_token,
                'cached_date': datetime.now().date().isoformat(),
                'cached_at': datetime.now().isoformat()
            }
            with open(self.token_cache_file, 'w') as f:
                json.dump(cache_data, f, indent=2)
            print(f"✓ Access token cached to {self.token_cache_file}")
        except Exception as e:
            print(f"Warning: Could not save token to cache: {e}")
    
    def login(self, request_token=None):
        """
        Handle login flow
        
        Args:
            request_token: Request token obtained after login (if None, generates login URL)
            
        Returns:
            access_token if login successful, None otherwise
        """
        if request_token is None:
            # Generate login URL for manual login
            login_url = self.kite.login_url()
            print(f"Please visit this URL to login: {login_url}")
            print("\nAfter logging in, you'll be redirected to your redirect URL.")
            print("Extract the 'request_token' parameter from the redirect URL.")
            print("\nExample: If redirect URL is: https://your-redirect-url.com/?request_token=xxx&action=login")
            print("Then request_token is: xxx")
            return None
        
        try:
            # Generate session with request token
            data = self.kite.generate_session(request_token, api_secret=self.api_secret)
            self.access_token = data["access_token"]
            self.kite.set_access_token(self.access_token)
            print("Login successful! Access token obtained.")
            
            # Save token to cache
            self.save_token_to_cache(self.access_token)
            
            return self.access_token
        except Exception as e:
            print(f"Login failed: {e}")
            return None
    
    def ensure_authenticated(self):
        """
        Ensure we have a valid access token (load from cache or prompt for login)
        
        Returns:
            True if authenticated, False otherwise
        """
        # Try loading from cache first
        cached_token = self.load_cached_token()
        if cached_token:
            self.access_token = cached_token
            self.kite.set_access_token(cached_token)
            return True
        
        # Try environment variable
        env_token = os.getenv('KITE_ACCESS_TOKEN')
        if env_token:
            self.access_token = env_token
            self.kite.set_access_token(env_token)
            self.save_token_to_cache(env_token)
            print("✓ Using access token from environment variable")
            return True
        
        # Need to login
        return False
    
    def get_nifty50_options(self, expiry_date=None, force_refresh=False, cache_duration_hours=24):
        """
        Fetch Nifty50 option chain data with caching
        
        Args:
            expiry_date: Optional expiry date filter (YYYY-MM-DD format)
                        If None, fetches all available expiries
            force_refresh: If True, forces refresh from API regardless of cache
            cache_duration_hours: Hours until cache expires (default: 24)
        
        Returns:
            DataFrame with Nifty50 option instruments
        """
        cache_file = Path("nifty50_options_cache.csv")
        cache_meta_file = Path("nifty50_options_cache_meta.json")
        
        # Check if cache exists and is valid
        if not force_refresh and cache_file.exists() and cache_meta_file.exists():
            try:
                with open(cache_meta_file, 'r') as f:
                    cache_meta = json.load(f)
                
                cache_time = datetime.fromisoformat(cache_meta['cached_at'])
                age_hours = (datetime.now() - cache_time).total_seconds() / 3600
                
                if age_hours < cache_duration_hours:
                    print(f"Loading instruments from cache (age: {age_hours:.1f} hours)...")
                    df = pd.read_csv(cache_file, parse_dates=['expiry'])
                    
                    # Filter if expiry_date specified
                    if expiry_date:
                        df = df[df['expiry'] == pd.to_datetime(expiry_date)]
                    
                    print(f"Found {len(df)} Nifty50 option instruments from cache")
                    return df
                else:
                    print(f"Cache expired ({age_hours:.1f} hours old, limit: {cache_duration_hours} hours)")
            except Exception as e:
                print(f"Error reading cache: {e}. Fetching fresh data...")
        
        # Fetch fresh data from API
        try:
            print("Fetching instrument data from API...")
            # Fetch all NFO (NSE Futures and Options) instruments
            instruments = self.kite.instruments("NFO")
            df = pd.DataFrame(instruments)
            
            # Filter for Nifty50 options
            # Nifty50 options have name='NIFTY' and segment contains 'OPT'
            nifty_options = df[
                (df['name'] == 'NIFTY') & 
                (df['segment'].str.contains('OPT', na=False))
            ].copy()
            
            # Save to cache
            try:
                nifty_options.to_csv(cache_file, index=False)
                cache_meta = {
                    'cached_at': datetime.now().isoformat(),
                    'instrument_count': len(nifty_options)
                }
                with open(cache_meta_file, 'w') as f:
                    json.dump(cache_meta, f, indent=2)
                print(f"Instruments cached to {cache_file}")
            except Exception as e:
                print(f"Warning: Could not save cache: {e}")
            
            # Filter if expiry_date specified
            if expiry_date:
                nifty_options = nifty_options[
                    nifty_options['expiry'] == pd.to_datetime(expiry_date)
                ]
            
            print(f"Found {len(nifty_options)} Nifty50 option instruments")
            return nifty_options
        except Exception as e:
            print(f"Error fetching instruments: {e}")
            # Try to load from cache as fallback
            if cache_file.exists():
                print("Attempting to load from cache as fallback...")
                try:
                    df = pd.read_csv(cache_file, parse_dates=['expiry'])
                    if expiry_date:
                        df = df[df['expiry'] == pd.to_datetime(expiry_date)]
                    return df
                except:
                    pass
            return pd.DataFrame()
    
    def filter_options_by_expiry(self, nifty_options_df, max_expiry_date):
        """
        Filter options to only include those expiring before max_expiry_date
        
        Args:
            nifty_options_df: DataFrame with option instruments
            max_expiry_date: Maximum expiry date (datetime.date or string 'YYYY-MM-DD')
        
        Returns:
            Filtered DataFrame
        """
        df = nifty_options_df.copy()
        
        # Convert expiry to datetime if not already
        df['expiry'] = pd.to_datetime(df['expiry'])
        
        # Convert max_expiry_date to datetime if string
        if isinstance(max_expiry_date, str):
            max_expiry_date = datetime.strptime(max_expiry_date, '%Y-%m-%d').date()
        elif isinstance(max_expiry_date, datetime):
            max_expiry_date = max_expiry_date.date()
        
        # Filter by expiry date: before max_expiry_date
        df = df[df['expiry'].dt.date < max_expiry_date]
        
        print(f"\nFiltered options:")
        print(f"  - Expiry before: {max_expiry_date}")
        print(f"  - Options after filtering: {len(df)}")
        
        if not df.empty:
            unique_expiries = df['expiry'].dt.date.unique()
            print(f"  - Unique expiry dates: {len(unique_expiries)}")
            if len(unique_expiries) <= 20:
                print(f"  - Expiry dates: {sorted(unique_expiries)}")
            else:
                print(f"  - Expiry dates: {sorted(unique_expiries)[:10]} ... (and {len(unique_expiries) - 10} more)")
        
        return df
    
    def get_current_option_prices(self, nifty_options_df):
        """
        Fetch current prices for all Nifty50 options
        
        Args:
            nifty_options_df: DataFrame with option instruments
        
        Returns:
            List of dictionaries with strike, option_type, expiry, and current_price
        """
        print(f"\nFetching current prices for {len(nifty_options_df)} options...")
        
        # Get all instrument tokens
        tokens = nifty_options_df['instrument_token'].tolist()
        
        # Kite API ltp() can handle up to 500 tokens at once
        # Split into batches if needed
        batch_size = 500
        all_prices = {}
        
        for i in range(0, len(tokens), batch_size):
            batch_tokens = tokens[i:i + batch_size]
            print(f"Fetching prices for batch {i//batch_size + 1} ({len(batch_tokens)} options)...")
            
            try:
                ltp_data = self.kite.ltp(batch_tokens)
                # ltp_data is a dict with token as key (as string)
                all_prices.update(ltp_data)
            except Exception as e:
                print(f"Error fetching prices for batch: {e}")
                continue
        
        # Combine with instrument data
        option_data = []
        for idx, row in nifty_options_df.iterrows():
            token = row['instrument_token']
            token_str = str(token)
            
            if token_str in all_prices:
                price_info = all_prices[token_str]
                current_price = price_info.get('last_price', 0)
                
                option_data.append({
                    'strike': row['strike'],
                    'option_type': row['instrument_type'],  # CE or PE
                    'expiry': pd.to_datetime(row['expiry']),
                    'current_price': current_price,
                    'instrument_token': token
                })
        
        print(f"\nSuccessfully fetched prices for {len(option_data)} options")
        return option_data
    
    def get_nifty_spot_price(self):
        """Get current Nifty50 spot price"""
        try:
            # Try NSE:NIFTY 50
            nifty_ltp = self.kite.ltp(["NSE:NIFTY 50"])
            spot_price = nifty_ltp["NSE:NIFTY 50"]["last_price"]
            print(f"Nifty50 spot price: ₹{spot_price:,.2f}")
            return spot_price
        except Exception as e:
            print(f"Error fetching Nifty spot price: {e}")
            try:
                # Alternative: use quote API
                quote = self.kite.quote(["NSE:NIFTY 50"])
                spot_price = quote["NSE:NIFTY 50"]["last_price"]
                print(f"Nifty50 spot price: ₹{spot_price:,.2f}")
                return spot_price
            except Exception as e2:
                print(f"Error: Could not fetch spot price. Using estimate.")
                return None


def black_scholes_price(S, K, T, r, sigma, option_type='call'):
    """
    Calculate Black-Scholes option price
    
    Args:
        S: Spot price
        K: Strike price
        T: Time to expiry (in years)
        r: Risk-free rate
        sigma: Volatility
        option_type: 'call' or 'put'
    
    Returns:
        Option price
    """
    if T <= 0:
        return max(S - K, 0) if option_type == 'call' else max(K - S, 0)
    
    d1 = (np.log(S / K) + (r + 0.5 * sigma ** 2) * T) / (sigma * np.sqrt(T))
    d2 = d1 - sigma * np.sqrt(T)
    
    if option_type == 'call':
        price = S * norm.cdf(d1) - K * np.exp(-r * T) * norm.cdf(d2)
    else:  # put
        price = K * np.exp(-r * T) * norm.cdf(-d2) - S * norm.cdf(-d1)
    
    return price


def calculate_implied_volatility(option_price, S, K, T, r, option_type='call'):
    """
    Calculate implied volatility from option price using Black-Scholes
    
    Args:
        option_price: Market price of the option
        S: Spot price
        K: Strike price
        T: Time to expiry (in years)
        r: Risk-free rate
        option_type: 'call' or 'put'
    
    Returns:
        Implied volatility (annualized, as decimal, e.g., 0.20 for 20%)
    """
    if option_price <= 0:
        return np.nan
    
    # Intrinsic value
    if option_type == 'call':
        intrinsic = max(S - K, 0)
    else:
        intrinsic = max(K - S, 0)
    
    # If option price is less than intrinsic, IV doesn't make sense
    if option_price < intrinsic:
        return np.nan
    
    # If T is 0 or very small, return NaN
    if T <= 0:
        return np.nan
    
    def objective(sigma):
        """Objective function for root finding"""
        try:
            return black_scholes_price(S, K, T, r, sigma, option_type) - option_price
        except:
            return np.nan
    
    try:
        # Use Brent's method to find IV
        # IV typically ranges from 0.01 (1%) to 5.0 (500%)
        iv = brentq(objective, 0.001, 5.0, maxiter=100)
        return iv
    except:
        # If root finding fails, return NaN
        return np.nan


def calculate_implied_volatilities(option_data, spot_price, risk_free_rate=0.06):
    """
    Calculate implied volatilities for all options
    
    Args:
        option_data: List of option dictionaries with strike, expiry, current_price, option_type
        spot_price: Current spot price of underlying
        risk_free_rate: Risk-free interest rate (default 6% = 0.06)
    
    Returns:
        List of option dictionaries with added 'implied_volatility' field
    """
    if spot_price is None or spot_price <= 0:
        print("Warning: Invalid spot price. Cannot calculate implied volatility.")
        return option_data
    
    today = datetime.now()
    option_data_with_iv = []
    
    print(f"\nCalculating implied volatilities (risk-free rate: {risk_free_rate*100:.2f}%)...")
    valid_count = 0
    invalid_count = 0
    
    for opt in option_data:
        expiry = pd.to_datetime(opt['expiry'])
        time_to_expiry = (expiry - today).total_seconds() / (365.25 * 24 * 3600)  # Convert to years
        
        if time_to_expiry <= 0:
            invalid_count += 1
            opt['implied_volatility'] = np.nan
            option_data_with_iv.append(opt)
            continue
        
        strike = opt['strike']
        option_price = opt['current_price']
        option_type = 'call' if opt['option_type'] == 'CE' else 'put'
        
        iv = calculate_implied_volatility(
            option_price, spot_price, strike, time_to_expiry, risk_free_rate, option_type
        )
        
        opt['implied_volatility'] = iv
        option_data_with_iv.append(opt)
        
        if not np.isnan(iv):
            valid_count += 1
        else:
            invalid_count += 1
    
    print(f"Calculated IV for {valid_count} options ({invalid_count} invalid/missing)")
    return option_data_with_iv


def create_3d_curve(option_data, option_type_filter=None, plot_type='scatter', show_iv=True):
    """
    Create a 3D visualization of implied volatility
    
    Args:
        option_data: List of dictionaries with strike, option_type, expiry, current_price, implied_volatility
        option_type_filter: Filter by 'CE' or 'PE' (None for all)
        plot_type: 'scatter' for scatter plot, 'surface' for interpolated surface
        show_iv: If True, show implied volatility; otherwise show price
    """
    print("\nPreparing data for 3D visualization...")
    
    # Filter data
    filtered_data = option_data
    if option_type_filter:
        filtered_data = [opt for opt in option_data if opt['option_type'] == option_type_filter]
    
    if not filtered_data:
        print("No data available for visualization")
        return
    
    # Prepare arrays for plotting
    expiries = []
    strikes = []
    values = []
    
    for opt in filtered_data:
        if show_iv:
            # Use implied volatility, filter out NaN values
            if 'implied_volatility' in opt and not np.isnan(opt['implied_volatility']):
                expiries.append(opt['expiry'])
                strikes.append(opt['strike'])
                values.append(opt['implied_volatility'])
        else:
            # Use price
            expiries.append(opt['expiry'])
            strikes.append(opt['strike'])
            values.append(opt['current_price'])
    
    if not expiries:
        print("No valid data available for visualization")
        return
    
    # Convert to numpy arrays
    # Use ordinal dates for expiry (convert datetime to numeric)
    expiries_np = np.array([pd.to_datetime(e).toordinal() for e in expiries])
    strikes_np = np.array(strikes)
    values_np = np.array(values)
    
    # Create 3D plot
    fig = plt.figure(figsize=(16, 12))
    ax = fig.add_subplot(111, projection='3d')
    
    if plot_type == 'surface':
        # Create surface plot with interpolation
        try:
            from scipy.interpolate import griddata
            
            # Create a regular grid
            unique_expiries = np.unique(expiries_np)
            unique_strikes = np.unique(strikes_np)
            
            # Limit grid size for performance
            if len(unique_expiries) > 50:
                unique_expiries = np.linspace(expiries_np.min(), expiries_np.max(), 50)
            if len(unique_strikes) > 50:
                unique_strikes = np.linspace(strikes_np.min(), strikes_np.max(), 50)
            
            X_grid, Y_grid = np.meshgrid(unique_expiries, unique_strikes)
            
            # Interpolate values onto the grid
            Z_grid = griddata(
                (expiries_np, strikes_np), values_np,
                (X_grid, Y_grid), method='cubic', fill_value=np.nan
            )
            
            # Create surface plot
            surf = ax.plot_surface(X_grid, Y_grid, Z_grid, 
                                  cmap='viridis', alpha=0.8,
                                  linewidth=0, antialiased=True)
            
            cbar = plt.colorbar(surf, ax=ax, shrink=0.5, aspect=20)
            
        except ImportError:
            print("scipy not available, falling back to scatter plot")
            plot_type = 'scatter'
        except Exception as e:
            print(f"Surface plot failed: {e}, falling back to scatter plot")
            plot_type = 'scatter'
    
    if plot_type == 'scatter':
        # Create scatter plot with color mapping
        scatter = ax.scatter(expiries_np, strikes_np, values_np, 
                            c=values_np, cmap='viridis', 
                            s=50, alpha=0.7, edgecolors='black', 
                            linewidth=0.5, depthshade=True)
        
        # Add colorbar
        cbar = plt.colorbar(scatter, ax=ax, shrink=0.5, aspect=20)
    
    if show_iv:
        cbar.set_label('Implied Volatility', rotation=270, labelpad=20)
        z_label = 'Implied Volatility (annualized)'
        title_suffix = 'Implied Volatility'
    else:
        cbar.set_label('Option Price (₹)', rotation=270, labelpad=20)
        z_label = 'Option Price (₹)'
        title_suffix = 'Current Prices'
    
    # Set labels
    ax.set_xlabel('Expiry Date', labelpad=10, fontsize=12)
    ax.set_ylabel('Strike Price', labelpad=10, fontsize=12)
    ax.set_zlabel(z_label, labelpad=10, fontsize=12)
    
    # Format expiry axis
    expiry_ticks = ax.get_xticks()
    if len(expiry_ticks) > 0:
        expiry_labels = []
        for tick in expiry_ticks:
            try:
                expiry_labels.append(pd.Timestamp.fromordinal(int(tick)).strftime('%Y-%m-%d'))
            except:
                expiry_labels.append('')
        ax.set_xticklabels(expiry_labels, rotation=45, ha='right', fontsize=8)
    
    # Set title
    option_type_str = option_type_filter if option_type_filter else "All Options"
    plot_type_str = plot_type.capitalize()
    ax.set_title(f'Nifty50 Option Chain 3D {plot_type_str} ({option_type_str})\n{title_suffix}', 
                fontsize=16, pad=20, fontweight='bold')
    
    # Set viewing angle for better visualization
    ax.view_init(elev=20, azim=45)
    
    # Adjust layout
    plt.tight_layout()
    
    # Show plot
    print("\nDisplaying 3D visualization...")
    plt.show()
    
    # Also save the plot
    output_file = f'nifty50_options_3d_{option_type_filter or "all"}_{plot_type}.png'
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f"Plot saved as: {output_file}")


def main():
    """Main function to run the program"""
    
    # Configuration
    # API_KEY = os.getenv('KITE_API_KEY', 'your_api_key_here')
    # API_SECRET = os.getenv('KITE_API_SECRET', 'your_api_secret_here')
    API_KEY = "xxx"
    API_SECRET = "xxx"
    
    # Check if credentials are set
    if API_KEY == 'your_api_key_here' or API_SECRET == 'your_api_secret_here':
        print("=" * 60)
        print("SETUP REQUIRED:")
        print("=" * 60)
        print("1. Set your Kite Connect API credentials:")
        print("   export KITE_API_KEY='your_api_key'")
        print("   export KITE_API_SECRET='your_api_secret'")
        print("\n   OR edit main.py to set them directly")
        print("=" * 60)
        return
    
    # Initialize handler
    handler = KiteConnectHandler(API_KEY, API_SECRET)
    
    # Step 1: Authentication (uses cached token if available)
    print("=" * 60)
    print("STEP 1: AUTHENTICATION")
    print("=" * 60)
    
    # Try to authenticate using cached token or environment variable
    if not handler.ensure_authenticated():
        # Need to login
        print("\nAuthentication required. Please login...")
        request_token = input("\nEnter request_token (or press Enter to generate login URL): ").strip()
        if not request_token:
            handler.login()
            request_token = input("\nEnter request_token after logging in: ").strip()
        
        access_token = handler.login(request_token)
        if not access_token:
            print("Login failed. Exiting...")
            return
    
    # Step 2: Fetch Nifty50 options
    print("\n" + "=" * 60)
    print("STEP 2: FETCH NIFTY50 OPTIONS")
    print("=" * 60)
    
    # Use cached instruments if available (refresh daily by default)
    # Set force_refresh=True to always fetch fresh data
    nifty_options = handler.get_nifty50_options(force_refresh=False, cache_duration_hours=24)
    if nifty_options.empty:
        print("No Nifty50 options found. Exiting...")
        return
    
    print(f"\nTotal Nifty50 options found: {len(nifty_options)}")
    
    # Filter options to only include those expiring before January 26, 2026
    print("\nFiltering options by expiry date...")
    # nifty_options = handler.filter_options_by_expiry(
    #     nifty_options,
    #     max_expiry_date='2026-01-26'
    # )
    
    if nifty_options.empty:
        print("No options found after filtering. Exiting...")
        return
    
    print(f"\nSample filtered options data:")
    print(nifty_options[['instrument_token', 'strike', 'instrument_type', 
                         'expiry']].head(10))
    
    # Step 3: Fetch current option prices
    print("\n" + "=" * 60)
    print("STEP 3: FETCH CURRENT OPTION PRICES")
    print("=" * 60)
    
    option_data = handler.get_current_option_prices(nifty_options)
    
    if not option_data:
        print("No option prices retrieved. Exiting...")
        return
    
    # Step 4: Get Nifty spot price and calculate implied volatility
    print("\n" + "=" * 60)
    print("STEP 4: CALCULATE IMPLIED VOLATILITY")
    print("=" * 60)
    
    spot_price = handler.get_nifty_spot_price()
    
    # Calculate implied volatilities (using 6% risk-free rate, can be adjusted)
    option_data = calculate_implied_volatilities(option_data, spot_price, risk_free_rate=0.06)
    
    # Step 5: Create 3D visualization
    print("\n" + "=" * 60)
    print("STEP 5: CREATE 3D IMPLIED VOLATILITY VISUALIZATION")
    print("=" * 60)
    print("\n3D Plot: X-axis = Expiry Date, Y-axis = Strike Price, Z-axis = Implied Volatility")
    
    # Create visualization for Call options
    create_3d_curve(option_data, option_type_filter='CE', plot_type='scatter', show_iv=True)
    
    # Create visualization for Put options
    create_3d_curve(option_data, option_type_filter='PE', plot_type='scatter', show_iv=True)
    
    # Create visualization for all options
    create_3d_curve(option_data, option_type_filter=None, plot_type='scatter', show_iv=True)
    
    print("\n" + "=" * 60)
    print("PROGRAM COMPLETED SUCCESSFULLY!")
    print("=" * 60)


if __name__ == "__main__":
    main()

