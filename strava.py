import requests
import json
import pandas as pd
import sys
import os
from dotenv import load_dotenv

ALL_STREAMS = ["time", "distance", "latlng", "alititude", "velocity_smooth", "heartrate", "cadence", "watts", "temp", "moving", "grade_smooth"]
SELECTED_FIELDS = [
    'name', 'distance', 'moving_time', 'elapsed_time', 'total_elevation_gain',
    'start_date', 'start_date_local', 'timezone', 'utc_offset',
    'start_latlng', 'end_latlng', 'average_speed', 'max_speed', 'average_cadence', 'average_heartrate', 'max_heartrate',
    'elev_high', 'elev_low'
]

load_dotenv()

CLIENT_ID = os.getenv("STRAVA_CLIENT_ID")
CLIENT_SECRET = os.getenv("STRAVA_CLIENT_SECRET")
REFRESH_TOKEN = os.getenv("STRAVA_REFRESH_TOKEN")

# STEP 1: Get access token
def get_access_token():
    response = requests.post(
        url='https://www.strava.com/oauth/token',
        data={
            'client_id': CLIENT_ID,
            'client_secret': CLIENT_SECRET,
            'grant_type': 'refresh_token',
            'refresh_token': REFRESH_TOKEN
        }
    )
    token_data = response.json()
    if 'access_token' not in token_data:
        print("Error getting access token:", token_data)
        return None
    return token_data['access_token']

access_token = get_access_token()
if not access_token:
    raise RuntimeError("Failed to get access token")

print("Access token:", access_token)

# STEP 2: Fetch all run activities
def get_all_activities(access_token, activity_type="Run", after=None):

    activities = []
    page = 1
    url = 'https://www.strava.com/api/v3/athlete/activities'
    headers = {'Authorization': f'Bearer {access_token}'}
    params = {'per_page': 200}

    if after:
        params["after"] = after

    while True:
        
        params['page'] = page
        r = requests.get(url, headers=headers, params=params)
        try:
            data = r.json()
        except Exception as e:
            print("Error decoding JSON:", e)
            print("Response content:", r.text)
            break

        if isinstance(data, dict) and 'errors' in data:
            print("Strava API error:", data)
            break

        if not isinstance(data, list):
            print("Unexpected response type:", type(data), data)
            break

        # Filter for run activities only
        runs = [a for a in data if a.get('type') == activity_type]
        activities.extend(runs)
        page += 1

        if len(data) < 200:
            break  # Last page

    return activities

def mps_to_kmh(mps):
    return 3.6 * mps

def mps_to_pace(mps):
    if mps == 0:
        return None
    return 1000 / (60 * mps)

def all_activities_df(access_token, activity_type="Run", after=None):
    activities = get_all_activities(access_token, activity_type, after)
    df = pd.json_normalize(
        activities, 
        sep="_"
    )

    # Filter selected columns
    df = df[SELECTED_FIELDS]

    # Expand lat lng coordinates
    df[['start_lat', 'start_lng']] = pd.DataFrame(df['start_latlng'].tolist(), index=df.index)
    df[['end_lat', 'end_lng']] = pd.DataFrame(df['end_latlng'].tolist(), index=df.index)
    df = df.drop(columns=['start_latlng', 'end_latlng'])

    # Convert speed to kmh and make associated pace column
    df['average_pace'] = df['average_speed'].apply(mps_to_pace)
    df['average_speed'] = df['average_speed'].apply(mps_to_kmh)
    df['max_pace'] = df['max_speed'].apply(mps_to_pace)
    df['max_speed'] = df['max_speed'].apply(mps_to_kmh)

    # Convert to total cadence
    df['average_cadence'] = df['average_cadence'] * 2

    # Conver distance from m to km
    df['distance'] = df['distance'] / 1000

    return df

def get_activity_stream(access_token, activity_id, stream="distance", print_response=False):
    url = f"https://www.strava.com/api/v3/activities/{activity_id}/streams"

    headers = {
        "Authorization": f"Bearer {access_token}"
    }
    params = {
        "keys": stream
    }
    response = requests.get(url, headers=headers, params=params)
    if response.status_code == 200:
        if print_response:
            print(json.dumps(response.json(), indent=4))
        return response.json()
    else:
        print("Error:", response.status_code, response.text)
        return None

def activity_data_df(access_token, activity_id, streams=["distance"]):
    stream_dict = {}
    for stream in streams:
        if stream in stream_dict:
            continue
        else:
            json_stream_data = get_activity_stream(access_token, activity_id, stream)
            for stream_data in json_stream_data:
                if stream_data["type"] == stream:
                    stream_dict[stream_data["type"]] = stream_data["data"]
    

    return pd.DataFrame(stream_dict)

def main():
    args = sys.argv
    if args[1] == "help":
        print("view all activity_id")
        print("view stream1 stream1 ... activity_id")
        print("pull all activity_id to output")
        print("python strava.py pull stream1 stream 2 ... activity_id to output")
    elif args[1] == "view":
        
        # python strava.py view all activity_id
        if args[2] == "all":
            activity_df = activity_data_df(access_token, args[3], streams=ALL_STREAMS)
            print(activity_df)

        # python strava.py view stream1 stream2 ... activity_id
        else:
            activity_df = activity_data_df(access_token, activity_id = args[-1], streams=args[2:-1])
            print(activity_df)

    elif args[1] == "pull":

        to_token_index = args.index("to") if "to" in args else -1
        if not to_token_index >= 0:
            print("Syntax error: 'to' token not found")
            return
        if to_token_index >= len(args) - 1:
            print("Syntax error: No output file specified")
            return
        output_file = args[to_token_index + 1]


        # python strava.py pull all activity_id to output
        if args[2] == "all":

            if args[3] == "activities":
                activities_df = all_activities_df(access_token)
                activities_df.to_csv(output_file)
            else:
                activity_df = activity_data_df(access_token, args[3], streams=ALL_STREAMS)
                activity_df.to_csv(output_file)

        # python strava.py pull stream1 stream 2 ... activity_id to output
        else:
            activity_df = activity_data_df(
                access_token, 
                activity_id = args[to_token_index - 1], 
                streams=args[3:to_token_index - 1])
            activity_df.to_csv(output_file)
    




if __name__ == "__main__":
    main()