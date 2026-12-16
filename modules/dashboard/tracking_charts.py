
import plotly.graph_objects as go


def tracking_profile(samples, field, title, unit, mask=None):

    timestamps = []
    values = []
    previous = None

    for sample in samples:

        value = (
            getattr(sample, field)
            if sample.error_code == 0
            else None
        )

        # Break azimuth lines at the 0/360 boundary.
        if (
            field == "azimuth_deg"
            and value is not None
            and previous is not None
            and abs(value - previous) > 180
        ):
            timestamps.append(sample.timestamp_utc)
            values.append(None)

        timestamps.append(sample.timestamp_utc)
        values.append(value)

        previous = value

    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=timestamps,
            y=values,
            mode="lines+markers",
            marker=dict(size=3),
            name=title,
            connectgaps=False
        )
    )

    if mask is not None:

        fig.add_hline(
            y=mask,
            line_dash="dash",
            line_color="red",
            annotation_text="Minimum Elevation Mask"
        )

    if field == "azimuth_deg":
        fig.update_yaxes(range=[0, 360])

    fig.update_layout(
        title=title,
        xaxis_title="Time (UTC)",
        yaxis_title=unit,
        template="plotly_white",
        hovermode="x unified"
    )

    return fig


def pass_ground_track(samples, station):

    latitudes = []
    longitudes = []
    timestamps = []

    previous_longitude = None

    for sample in samples:

        if (
            sample.error_code != 0
            or sample.latitude_deg is None
            or sample.longitude_deg is None
        ):
            latitudes.append(None)
            longitudes.append(None)
            timestamps.append(None)

            previous_longitude = None
            continue

        if (
            previous_longitude is not None
            and abs(
                sample.longitude_deg - previous_longitude
            ) > 180
        ):
            latitudes.append(None)
            longitudes.append(None)
            timestamps.append(None)

        latitudes.append(sample.latitude_deg)
        longitudes.append(sample.longitude_deg)
        timestamps.append(
            sample.timestamp_utc.isoformat()
        )

        previous_longitude = sample.longitude_deg

    fig = go.Figure()

    fig.add_trace(
        go.Scattergeo(
            lat=latitudes,
            lon=longitudes,
            mode="lines+markers",
            name="Satellite Pass",
            line=dict(color="seagreen", width=3),
            marker=dict(size=4),
            text=timestamps,
            connectgaps=False,
            hovertemplate=(
                "%{text}<br>"
                "Latitude: %{lat:.3f}°<br>"
                "Longitude: %{lon:.3f}°"
                "<extra></extra>"
            )
        )
    )

    fig.add_trace(
        go.Scattergeo(
            lat=[station.latitude_deg],
            lon=[station.longitude_deg],
            mode="markers",
            name=station.name,
            marker=dict(
                size=14,
                color="orange",
                symbol="diamond"
            )
        )
    )

    valid = [
        sample for sample in samples
        if sample.error_code == 0
        and sample.latitude_deg is not None
        and sample.longitude_deg is not None
    ]

    if valid:

        for sample, label, color in [
            (valid[0], "Contact Start", "green"),
            (valid[-1], "Contact End", "red")
        ]:

            fig.add_trace(
                go.Scattergeo(
                    lat=[sample.latitude_deg],
                    lon=[sample.longitude_deg],
                    mode="markers",
                    name=label,
                    marker=dict(size=12, color=color),
                    text=[sample.timestamp_utc.isoformat()],
                    hovertemplate="%{text}<extra></extra>"
                )
            )

    fig.update_geos(
        projection_type="equirectangular",
        showland=True,
        showocean=True,
        showcountries=True,
        showcoastlines=True,
        landcolor="rgb(225,230,220)",
        oceancolor="rgb(190,220,245)"
    )

    fig.update_layout(
        title="Individual Pass Ground Track",
        height=500
    )

    return fig


def pass_sky_plot(samples, station):

    radial = []
    angular = []
    timestamps = []

    for sample in samples:

        if (
            sample.error_code != 0
            or sample.elevation_deg is None
            or sample.azimuth_deg is None
            or sample.elevation_deg < 0
        ):
            radial.append(None)
            angular.append(None)
            timestamps.append(None)
            continue

        radial.append(90 - sample.elevation_deg)
        angular.append(sample.azimuth_deg)
        timestamps.append(
            sample.timestamp_utc.isoformat()
        )

    fig = go.Figure()

    fig.add_trace(
        go.Scatterpolar(
            r=radial,
            theta=angular,
            mode="lines+markers",
            name="Satellite Path",
            line=dict(color="seagreen", width=3),
            marker=dict(size=4),
            text=timestamps,
            connectgaps=False,
            hovertemplate=(
                "%{text}<br>"
                "Azimuth: %{theta:.2f}°"
                "<extra></extra>"
            )
        )
    )

    fig.add_trace(
        go.Scatterpolar(
            r=[90 - station.min_elevation_deg] * 361,
            theta=list(range(361)),
            mode="lines",
            name="Elevation Mask",
            line=dict(color="red", dash="dash")
        )
    )

    fig.update_layout(
        title="Individual Pass Polar Sky Plot",
        height=500,
        polar=dict(
            radialaxis=dict(
                range=[0, 90],
                tickvals=[0, 15, 30, 45, 60, 75, 90],
                ticktext=[
                    "90°", "75°", "60°",
                    "45°", "30°", "15°", "0°"
                ]
            ),
            angularaxis=dict(
                rotation=90,
                direction="clockwise",
                tickvals=[0, 90, 180, 270],
                ticktext=["N", "E", "S", "W"]
            )
        )
    )

    return fig
