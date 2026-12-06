import pandas as pd
from time import sleep
import numpy as np
import plotly.graph_objects as go
import plotly.express as px

# options_df: strike, option_type, expiry, current_price, instrument_token, expiry_num
def scatter_3d(df: pd.DataFrame):
    unique_expiry_nums = df['expiry_num'].unique()
    expiry_mapping = {expiry: i for i, expiry in enumerate(unique_expiry_nums)}
    df['expiry_index'] = df['expiry_num'].map(expiry_mapping)

    ce = df[df['option_type'] == 'CE']
    pe = df[df['option_type'] == 'PE']

    x_tick_labels = [f"Exp {i+1}" for i in range(len(unique_expiry_nums))]
    x_tick_positions = list(range(len(unique_expiry_nums)))

    fig = go.Figure()

    ce_sizes = np.clip(ce['current_price'] / ce['current_price'].max() * 10, 3, 10)
    pe_sizes = np.clip(pe['current_price'] / pe['current_price'].max() * 10, 3, 10)

    fig.add_trace(go.Scatter3d(
        x=ce['expiry_index'],
        y=ce['strike'],
        z=ce['current_price'],
        mode='markers',
        name='CE (Call)',
        marker=dict(
            size=ce_sizes,
            color='blue',
            opacity=0.7,
            symbol='circle',
            line=dict(width=1, color='darkblue')
        )
    ))

    fig.add_trace(go.Scatter3d(
        x=pe['expiry_index'],
        y=pe['strike'],
        z=pe['current_price'],
        mode='markers',
        name='PE (Put)',
        marker=dict(
            size=pe_sizes,
            color='red',
            opacity=0.7,
            symbol='diamond',
            line=dict(width=1, color='darkred')
        )
    ))

    fig.update_layout(
        title='3D Options Chain - Size Indicates Price',
        scene=dict(
            xaxis=dict(
                title='Expiry',
                ticktext=x_tick_labels,
                tickvals=x_tick_positions
            ),
            yaxis=dict(title='Strike'),
            zaxis=dict(title='Price')
        ),
        width=1000,
        height=700
    )

    fig.update_traces(hoverinfo='none')

    fig.show()
