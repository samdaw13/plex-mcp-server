import builtins
import contextlib
import os
from typing import TYPE_CHECKING, Any, cast

from mcp.types import ToolAnnotations
from plexapi.audio import Album, Artist, Track
from plexapi.base import PlexPartialObject
from plexapi.exceptions import NotFound
from plexapi.video import Episode, Movie, Show, Video

from ..logging_config import log_tool_call
from ..types.enums import ToolTag
from ..types.models import (
    AvailableArtworkItem,
    ErrorResponse,
    MediaArtworkResponse,
    MediaDeleteResponse,
    MediaDetailsListResponse,
    MediaDetailsResponse,
    MediaEditResponse,
    MediaListArtworkResponse,
    MediaSearchResponse,
    MediaSetArtworkResponse,
    SearchResultItem,
)
from . import connect_to_plex, mcp

if TYPE_CHECKING:
    from plexapi.video import Season


@mcp.tool(
    name="media_search",
    description="Search for media across all libraries",
    tags={ToolTag.READ.value},
    annotations=ToolAnnotations(readOnlyHint=True),
)
@log_tool_call
async def media_search(
    query: str, content_type: str | None = None
) -> MediaSearchResponse | ErrorResponse:
    """Search for media across all libraries.

    Args:
        query: Search term to look for
        content_type: Optional content type to limit search to (movie, show, episode, track, album, artist or use comma-separated values for HTTP API like movies,music,tv)
    """
    try:
        from urllib.parse import urlencode

        import requests

        # Get Plex URL and token from environment
        plex_url = os.environ.get("PLEX_URL", "").rstrip("/")
        plex_token = os.environ.get("PLEX_TOKEN", "")

        if not plex_url or not plex_token:
            return ErrorResponse(message="PLEX_URL or PLEX_TOKEN environment variables not set")

        # Prepare the search query parameters
        params = {
            "query": query,
            "X-Plex-Token": plex_token,
            "limit": 100,  # Ensure we get a good number of results
            "includeCollections": 1,
            "includeExternalMedia": 1,
        }

        # Add content type filter depending on the value provided
        if content_type:
            # Map content_type to searchTypes parameter if needed
            content_type_map = {
                "movie": "movies",
                "show": "tv",
                "episode": "tv",
                "track": "music",
                "album": "music",
                "artist": "music",
            }

            # If it contains a comma, it's already in searchTypes format
            if "," in content_type:
                params["searchTypes"] = content_type
            elif content_type in content_type_map:
                # Use searchTypes for better results
                params["searchTypes"] = content_type_map[content_type]
                # Also add the specific type filter for more precise filtering
                params["type"] = content_type
            else:
                # Just use the provided type directly
                params["type"] = content_type

        # Add headers for JSON response
        headers = {"Accept": "application/json"}

        # Construct the URL
        search_url = f"{plex_url}/library/search?{urlencode(params)}"

        # Make the request
        response = requests.get(search_url, headers=headers, timeout=10)
        response.raise_for_status()
        data = response.json()
        print(data)

        # For consistency, return in the same format as before but using the direct HTTP response
        if "MediaContainer" not in data or "SearchResult" not in data.get("MediaContainer", {}):
            return MediaSearchResponse(
                status="success",
                message=f"No results found for '{query}'.",
                total_count=0,
                results_by_type={},
            )

        # Format and organize search results
        results_by_type: dict[str, list[dict[str, Any] | SearchResultItem]] = {}
        total_count = 0

        for search_result in data["MediaContainer"]["SearchResult"]:
            if "Metadata" not in search_result:
                continue

            item = search_result["Metadata"]
            item_type = item.get("type", "unknown")

            # Map content_type for filtering
            content_type_map_filter = {
                "movie": "movies",
                "show": "tv",
                "episode": "tv",
                "track": "music",
                "album": "music",
                "artist": "music",
            }

            # Apply additional filter only when content_type is specified and not comma-separated
            # This is to ensure we only return the exact type the user asked for
            if (
                content_type
                and "," not in content_type
                and content_type not in content_type_map_filter
                and item_type != content_type
            ):
                continue

            # When specific content_type is requested but internal mapping is used,
            # ensure we only return that specific type
            if (
                content_type
                and content_type in content_type_map_filter
                and "," not in content_type
                and content_type != item_type
            ):
                continue

            if item_type not in results_by_type:
                results_by_type[item_type] = []

            # Extract relevant information based on item type
            formatted_item = {
                "title": item.get("title", "Unknown"),
                "type": item_type,
                "rating_key": item.get("ratingKey"),
            }

            if item_type == "movie":
                formatted_item["year"] = item.get("year")
                formatted_item["rating"] = item.get("rating")
                formatted_item["summary"] = item.get("summary")

            elif item_type == "show":
                formatted_item["year"] = item.get("year")
                formatted_item["summary"] = item.get("summary")

            elif item_type == "season":
                formatted_item["show_title"] = item.get("parentTitle", "Unknown Show")
                formatted_item["season_number"] = item.get("index")

            elif item_type == "episode":
                formatted_item["show_title"] = item.get("grandparentTitle", "Unknown Show")
                formatted_item["season_number"] = item.get("parentIndex")
                formatted_item["episode_number"] = item.get("index")

            elif item_type == "track":
                formatted_item["artist"] = item.get("grandparentTitle", "Unknown Artist")
                formatted_item["album"] = item.get("parentTitle", "Unknown Album")
                formatted_item["track_number"] = item.get("index")
                formatted_item["duration"] = item.get("duration")
                formatted_item["library"] = item.get("librarySectionTitle")

            elif item_type == "album":
                formatted_item["artist"] = item.get("parentTitle", "Unknown Artist")
                formatted_item["year"] = item.get("parentYear")
                formatted_item["library"] = item.get("librarySectionTitle")

            elif item_type == "artist":
                formatted_item["art"] = item.get("art")
                formatted_item["thumb"] = item.get("thumb")
                formatted_item["library"] = item.get("librarySectionTitle")

            # Add any media info if available
            if "Media" in item:
                media_info = (
                    item["Media"][0]
                    if isinstance(item["Media"], list) and item["Media"]
                    else item["Media"]
                )
                if isinstance(media_info, dict):
                    if item_type in ["movie", "show", "episode"]:
                        formatted_item["resolution"] = media_info.get("videoResolution")
                        formatted_item["container"] = media_info.get("container")
                        formatted_item["codec"] = media_info.get("videoCodec")
                    elif item_type in ["track"]:
                        formatted_item["audio_codec"] = media_info.get("audioCodec")
                        formatted_item["bitrate"] = media_info.get("bitrate")
                        formatted_item["container"] = media_info.get("container")

            # Add thumbnail/artwork info
            if item_type == "track":
                if "thumb" in item:
                    formatted_item["thumb"] = item.get("thumb")
                if "parentThumb" in item:
                    formatted_item["album_thumb"] = item.get("parentThumb")
                if "grandparentThumb" in item:
                    formatted_item["artist_thumb"] = item.get("grandparentThumb")
                if "art" in item:
                    formatted_item["art"] = item.get("art")

            results_by_type[item_type].append(formatted_item)
            total_count += 1

        # For cleaner display, organize by type
        type_order = ["track", "album", "artist", "movie", "show", "season", "episode"]
        ordered_results: dict[str, list[dict[str, Any] | SearchResultItem]] = {}
        for type_name in type_order:
            if type_name in results_by_type:
                ordered_results[type_name] = results_by_type[type_name]

        # Add any remaining types
        for type_name in results_by_type:
            if type_name not in ordered_results:
                ordered_results[type_name] = results_by_type[type_name]

        return MediaSearchResponse(
            status="success",
            message=f"Found {total_count} results for '{query}'",
            query=query,
            content_type=content_type,
            total_count=total_count,
            results_by_type=ordered_results,
        )
    except Exception as e:
        return ErrorResponse(message=f"Error searching: {str(e)}")


@mcp.tool(
    name="media_get_details",
    description="Get detailed information about a specific media item",
    tags={ToolTag.READ.value},
    annotations=ToolAnnotations(readOnlyHint=True),
)
@log_tool_call
async def media_get_details(
    media_title: str | None = None,
    media_id: int | None = None,
    library_name: str | None = None,
) -> MediaDetailsResponse | MediaDetailsListResponse | ErrorResponse:
    """Get detailed information about a specific media item using PlexAPI's Media and Mixin functions.

    Args:
        media_title: Title of the media to get details for (optional if media_id is provided)
        media_id: Plex media ID/rating key to directly fetch the item (optional if media_title is provided)
        library_name: Optional library name to limit search to when using media_title
    """
    try:
        plex = connect_to_plex()

        # Validate that at least one identifier is provided
        if media_id is None and not media_title:
            return ErrorResponse(message="Either media_id or media_title must be provided.")

        # Search for the media
        if media_id is not None:
            # If media_id is provided, use it to directly fetch the item
            try:
                media: PlexPartialObject | None = plex.fetchItem(media_id)
                if media:
                    details = get_media_details(media)
                    return MediaDetailsResponse(**details)
                else:
                    return ErrorResponse(message=f"Media with ID {media_id} not found")
            except Exception as e:
                return ErrorResponse(
                    message=f"Could not find media with ID {media_id}. Error: {str(e)}"
                )
        else:
            # Otherwise search by title
            results = []
            if library_name:
                try:
                    target_section = plex.library.section(library_name)
                    results = target_section.search(query=media_title)
                except Exception as e:
                    return ErrorResponse(
                        message=f"Error searching library '{library_name}': {str(e)}"
                    )
            else:
                # Search in all libraries, including specific searches for music content
                results = plex.search(query=media_title)

                # If no results or we want to specifically check music libraries
                if not results or (
                    media_title
                    and any(
                        word in media_title.lower()
                        for word in ["song", "track", "album", "artist", "music"]
                    )
                ):
                    # Get all music libraries
                    music_libraries = [
                        section for section in plex.library.sections() if section.type == "artist"
                    ]

                    # Search in each music library
                    for library in music_libraries:
                        # Try searching for tracks
                        track_results = library.search(query=media_title, libtype="track")
                        results.extend(track_results)

                        # Try searching for albums
                        album_results = library.search(query=media_title, libtype="album")
                        results.extend(album_results)

                        # Try searching for artists
                        artist_results = library.search(query=media_title, libtype="artist")
                        results.extend(artist_results)

            if not results:
                return ErrorResponse(message=f"No media found matching '{media_title}'.")

            # Multiple results handling - return all matches
            if len(results) > 1:
                simplified_results = []
                for item in results:
                    try:
                        simplified_results.append(
                            {
                                "title": getattr(item, "title", "Unknown"),
                                "type": getattr(item, "type", "unknown"),
                                "id": getattr(item, "ratingKey", None),
                            }
                        )
                    except Exception:
                        # Skip items that cause errors
                        continue

                # Only return results that have valid data
                simplified_results = [item for item in simplified_results if item["id"] is not None]

                if simplified_results:
                    return MediaDetailsListResponse(items=simplified_results)
                else:
                    return ErrorResponse(
                        message=f"Found results for '{media_title}' but couldn't process them properly."
                    )
            else:
                # Single result
                details = get_media_details(results[0])
                return MediaDetailsResponse(**details)

    except Exception as e:
        return ErrorResponse(message=f"Error getting media details: {str(e)}")


# Helper function to extract media details
def get_media_details(
    media: PlexPartialObject | Artist | Movie | Video | Show | Episode,
) -> dict[str, Any]:
    """Extract details from a media object and return as a dictionary."""

    # Format duration as HH:MM:SS
    def format_duration(ms: int | None) -> str | None:
        if not ms:
            return None
        # Convert milliseconds to seconds
        seconds = ms // 1000
        # Calculate hours, minutes, seconds
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        seconds = seconds % 60
        # Format as HH:MM:SS
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

    added_at_value = getattr(media, "addedAt", None)
    details = {
        "title": getattr(media, "title", "Unknown"),
        "type": getattr(media, "type", "unknown"),
        "id": getattr(media, "ratingKey", None),
        "added_at": added_at_value.strftime("%Y-%m-%d %H:%M:%S")
        if added_at_value is not None
        else None,
        "rating": getattr(media, "rating", None),
        "content_rating": getattr(media, "contentRating", None),
        "duration": format_duration(getattr(media, "duration", None))
        if hasattr(media, "duration") and media.duration
        else None,
        "studio": getattr(media, "studio", None),
        "year": getattr(media, "year", None),
    }

    # Add type-specific fields
    if isinstance(media, Movie) and media.type == "movie":
        details["summary"] = getattr(media, "summary", None) if hasattr(media, "summary") else None
        details["rating"] = (
            getattr(media, "userRating", None)
            if hasattr(media, "userRating")
            else getattr(media, "rating", None)
        )
    elif isinstance(media, Show) and media.type == "show":
        try:
            details["summary"] = (
                getattr(media, "summary", None) if hasattr(media, "summary") else None
            )

            # Fix rating display - check for userRating first, then regular rating
            user_rating = getattr(media, "userRating", None)
            if user_rating is not None:
                details["rating"] = user_rating
            # Make sure to keep the content rating
            details["content_rating"] = getattr(media, "contentRating", None)

            details["seasons_count"] = (
                len(media.seasons()) if hasattr(media, "seasons") and callable(media.seasons) else 0
            )
            details["episodes_count"] = (
                len(media.episodes())
                if hasattr(media, "episodes") and callable(media.episodes)
                else 0
            )

            # Add list of seasons with episodes
            if hasattr(media, "seasons") and callable(media.seasons):
                seasons: list[Season] = [season for season in media.seasons() if season is not None]
                seasons_list = []

                for season in seasons:
                    season_data: dict[str, Any] = {
                        "title": getattr(
                            season, "title", f"Season {getattr(season, 'index', 'Unknown')}"
                        ),
                        "id": getattr(season, "ratingKey", None),
                        "season_number": getattr(season, "index", None),
                        "episodes_count": 0,
                        "episodes": [],
                    }

                    # Add episodes for this season
                    if hasattr(season, "episodes") and callable(season.episodes):
                        try:
                            episodes: list[Episode] = [
                                episodes for episodes in season.episodes() if episodes is not None
                            ]
                            season_data["episodes_count"] = len(episodes)

                            for episode in episodes:
                                if not season_data["episodes"]:
                                    season_data["episodes"] = []
                                episode_data = {
                                    "title": getattr(episode, "title", "Unknown"),
                                    "id": getattr(episode, "ratingKey", None),
                                    "episode_number": getattr(episode, "index", None),
                                    "duration": format_duration(getattr(episode, "duration", None))
                                    if hasattr(episode, "duration") and episode.duration
                                    else None,
                                }
                                season_data["episodes"].append(episode_data)
                        except Exception as e:
                            season_data["error"] = str(e)

                    seasons_list.append(season_data)

                details["seasons"] = seasons_list
        except Exception as e:
            details["summary"] = None
            details["seasons_count"] = 0
            details["episodes_count"] = 0
            details["error_details"] = str(e)
    elif isinstance(media, Episode) and media.type == "episode":
        details["show_title"] = getattr(media, "grandparentTitle", None)
        details["season_number"] = getattr(media, "parentIndex", None)
        details["episode_number"] = getattr(media, "index", None)
        details["summary"] = getattr(media, "summary", None) if hasattr(media, "summary") else None
        details["rating"] = (
            getattr(media, "userRating", None)
            if hasattr(media, "userRating")
            else getattr(media, "rating", None)
        )

        # Remove studio field for episodes
        if "studio" in details:
            del details["studio"]
    elif isinstance(media, Artist) and media.type == "artist":
        try:
            details["summary"] = (
                getattr(media, "summary", None) if hasattr(media, "summary") else None
            )
            details["albums_count"] = (
                len(media.albums()) if hasattr(media, "albums") and callable(media.albums) else 0
            )
            details["tracks_count"] = (
                len(media.tracks()) if hasattr(media, "tracks") and callable(media.tracks) else 0
            )
            details["rating"] = (
                getattr(media, "userRating", None)
                if hasattr(media, "userRating")
                else getattr(media, "rating", None)
            )

            # Remove fields not needed for artists
            if "content_rating" in details:
                del details["content_rating"]
            if "duration" in details:
                del details["duration"]
            if "studio" in details:
                del details["studio"]
            if "year" in details:
                del details["year"]

            # Add list of albums
            if hasattr(media, "albums") and callable(media.albums):
                albums: list[Album] = [album for album in media.albums() if album is not None]
                albums_list = []
                for album in albums:
                    albums_list.append(
                        {
                            "title": getattr(album, "title", "Unknown"),
                            "id": getattr(album, "ratingKey", None),
                            "year": getattr(album, "year", None),
                            "tracks_count": len(album.tracks())
                            if hasattr(album, "tracks") and callable(album.tracks)
                            else 0,
                        }
                    )
                details["albums"] = albums_list
        except Exception as e:
            details["summary"] = None
            details["albums_count"] = 0
            details["tracks_count"] = 0
            details["error_details"] = str(e)
    elif isinstance(media, Album) and media.type == "album":
        details["summary"] = getattr(media, "summary", None) if hasattr(media, "summary") else None
        details["artist"] = getattr(media, "parentTitle", "Unknown Artist")
        details["artist_id"] = getattr(media, "parentRatingKey", None)
        details["rating"] = (
            getattr(media, "userRating", None)
            if hasattr(media, "userRating")
            else getattr(media, "rating", None)
        )

        # Remove content_rating field for albums
        if "content_rating" in details:
            del details["content_rating"]

        try:
            # Calculate total duration of all tracks
            total_duration_ms = 0
            if hasattr(media, "tracks") and callable(media.tracks):
                tracks = media.tracks()
                details["tracks_count"] = len(tracks)

                # Add list of tracks and calculate total duration
                tracks_list = []
                for track in tracks:
                    track_duration = getattr(track, "duration", 0) or 0
                    total_duration_ms += track_duration

                    tracks_list.append(
                        {
                            "title": getattr(track, "title", "Unknown"),
                            "id": getattr(track, "ratingKey", None),
                            "track_number": getattr(track, "index", None),
                            "duration": format_duration(track_duration) if track_duration else None,
                        }
                    )
                details["tracks"] = tracks_list

                # Format total duration
                if total_duration_ms > 0:
                    # Convert milliseconds to seconds
                    seconds = total_duration_ms // 1000

                    # Calculate days, hours, minutes, seconds
                    days = seconds // 86400
                    seconds %= 86400
                    hours = seconds // 3600
                    seconds %= 3600
                    minutes = seconds // 60
                    seconds %= 60

                    # Format as [DDD:]HH:MM:SS, omitting days if 0
                    if days > 0:
                        details["duration"] = f"{days}:{hours:02d}:{minutes:02d}:{seconds:02d}"
                    else:
                        details["duration"] = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
            else:
                details["tracks_count"] = 0

        except Exception as e:
            details["summary"] = None
            details["tracks_count"] = 0
            details["error_details"] = str(e)
    elif isinstance(media, Track) and media.type == "track":
        details["artist"] = getattr(media, "grandparentTitle", "Unknown Artist")
        details["artist_id"] = getattr(media, "grandparentRatingKey", None)
        details["album"] = getattr(media, "parentTitle", "Unknown Album")
        details["album_id"] = getattr(media, "parentRatingKey", None)
        details["track_number"] = getattr(media, "index", None)
        details["disc_number"] = getattr(media, "parentIndex", None)
        details["year"] = getattr(media, "year", None)
        details["rating"] = (
            getattr(media, "userRating", None)
            if hasattr(media, "userRating")
            else getattr(media, "rating", None)
        )
        details["view_count"] = getattr(media, "viewCount", 0)
        details["skip_count"] = getattr(media, "skipCount", 0)

        # Remove fields not needed for tracks
        if "studio" in details:
            del details["studio"]
        if "content_rating" in details:
            del details["content_rating"]
        if "summary" in details:
            del details["summary"]

        # If track doesn't have year, try to get it from the album
        if (
            details["year"] is None
            and hasattr(media, "album")
            and callable(getattr(media, "album", None))
        ):
            try:
                album: Album = cast("Album", media.album())  # type: ignore
                details["year"] = getattr(album, "year", None)
            except Exception:
                pass

    # Add collections
    if hasattr(media, "genres") and media.genres:
        details["genres"] = [genre.tag for genre in media.genres]

    if hasattr(media, "directors") and media.directors:
        details["directors"] = [director.tag for director in media.directors]

    if hasattr(media, "writers") and media.writers:
        details["writers"] = [writer.tag for writer in media.writers]

    if hasattr(media, "actors") and media.actors:
        details["actors"] = [actor.tag for actor in media.actors]

    return details


@mcp.tool(
    name="media_edit_metadata",
    description="Edit metadata for a specific media item",
    tags={ToolTag.WRITE.value},
    annotations=ToolAnnotations(idempotentHint=True),
)
@log_tool_call
async def media_edit_metadata(
    media_title: str,
    library_name: str | None = None,
    new_title: str | None = None,
    new_summary: str | None = None,
    new_rating: float | None = None,
    new_release_date: str | None = None,
    new_genre: str | None = None,
    remove_genre: str | None = None,
    new_director: str | None = None,
    new_studio: str | None = None,
    new_tags: list[str] | None = None,
) -> MediaEditResponse | ErrorResponse:
    """Edit metadata for a specific media item.

    Args:
        media_title: Title of the media to edit
        library_name: Optional library name to limit search to
        new_title: New title for the item
        new_summary: New summary/description
        new_rating: New rating (0-10)
        new_release_date: New release date (YYYY-MM-DD)
        new_genre: New genre to add
        remove_genre: Genre to remove
        new_director: New director to add (movies only)
        new_studio: New studio to set
        new_tags: List of tags to add
    """
    try:
        plex = connect_to_plex()

        # Search for the media
        if library_name:
            try:
                library = plex.library.section(library_name)
                results = library.search(query=media_title)
            except NotFound:
                return ErrorResponse(message=f"Library '{library_name}' not found.")
        else:
            results = plex.search(query=media_title)

        if not results:
            return ErrorResponse(message=f"No media found matching '{media_title}'.")

        if len(results) > 1:
            return ErrorResponse(
                message=f"Multiple items found with title '{media_title}'. Please specify a library or use a more specific title."
            )

        media = results[0]
        changes_made = []

        # Use the appropriate mixin methods based on metadata field
        if new_title:
            try:
                media.editTitle(new_title)
                changes_made.append(f"title changed to '{new_title}'")
            except Exception as e:
                return ErrorResponse(message=f"Error setting title: {str(e)}")

        if new_summary:
            try:
                media.editSummary(new_summary)
                changes_made.append("summary updated")
            except Exception as e:
                return ErrorResponse(message=f"Error setting summary: {str(e)}")

        if new_rating is not None:
            try:
                media.rate(new_rating)
                changes_made.append(f"rating changed to {new_rating}")
            except Exception as e:
                return ErrorResponse(message=f"Error setting rating: {str(e)}")

        if new_studio:
            try:
                if hasattr(media, "editStudio"):
                    media.editStudio(new_studio)
                    changes_made.append(f"studio changed to '{new_studio}'")
                else:
                    return ErrorResponse(
                        message="This media type doesn't support changing the studio"
                    )
            except Exception as e:
                return ErrorResponse(message=f"Error setting studio: {str(e)}")

        # Handle genres using the appropriate mixin methods
        if new_genre:
            try:
                if hasattr(media, "addGenre"):
                    # Check if genre already exists
                    existing_genres = [g.tag.lower() for g in getattr(media, "genres", [])]
                    if new_genre.lower() not in existing_genres:
                        media.addGenre(new_genre)
                        changes_made.append(f"added genre '{new_genre}'")
                else:
                    return ErrorResponse(message="This media type doesn't support adding genres")
            except Exception as e:
                return ErrorResponse(message=f"Error adding genre: {str(e)}")

        if remove_genre:
            try:
                if hasattr(media, "removeGenre"):
                    # Find the genre object by tag name
                    matching_genres = [
                        g for g in media.genres if g.tag.lower() == remove_genre.lower()
                    ]
                    if matching_genres:
                        media.removeGenre(matching_genres[0])
                        changes_made.append(f"removed genre '{remove_genre}'")
                else:
                    return ErrorResponse(message="This media type doesn't support removing genres")
            except Exception as e:
                return ErrorResponse(message=f"Error removing genre: {str(e)}")

        # Handle directors using the appropriate mixin methods
        if new_director and hasattr(media, "addDirector"):
            try:
                # Check if director already exists
                existing_directors = [d.tag.lower() for d in getattr(media, "directors", [])]
                if new_director.lower() not in existing_directors:
                    media.addDirector(new_director)
                    changes_made.append(f"added director '{new_director}'")
            except Exception as e:
                return ErrorResponse(message=f"Error adding director: {str(e)}")

                # Add handling for release date
        if new_release_date:
            try:
                # Parse the date string (YYYY-MM-DD) to a datetime object
                from datetime import datetime

                date_obj = datetime.strptime(new_release_date, "%Y-%m-%d")
                if hasattr(media, "editOriginallyAvailable"):
                    media.editOriginallyAvailable(date_obj)
                    changes_made.append(f"updated release date to '{new_release_date}'")
                else:
                    return ErrorResponse(
                        message="This media type doesn't support editing release dates"
                    )
            except Exception as e:
                return ErrorResponse(message=f"Error updating release date: {str(e)}")

        # Handle tags/labels
        if new_tags:
            for tag in new_tags:
                try:
                    if hasattr(media, "addLabel"):
                        # Check if tag already exists
                        existing_labels = [
                            label.tag.lower() for label in getattr(media, "labels", [])
                        ]
                        if tag.lower() not in existing_labels:
                            media.addLabel(tag)
                            changes_made.append(f"added tag '{tag}'")
                    else:
                        return ErrorResponse(
                            message="This media type doesn't support adding tags/labels"
                        )
                except Exception as e:
                    return ErrorResponse(message=f"Error adding tag '{tag}': {str(e)}")

        # Refresh to apply changes
        # Changes might still be applied even if refresh fails
        with contextlib.suppress(Exception):
            media.refresh()

        if not changes_made:
            return MediaEditResponse(message=f"No changes were made to '{media.title}'.")

        return MediaEditResponse(
            message=f"Successfully updated metadata for '{media.title}'. Changes: {', '.join(changes_made)}."
        )
    except Exception as e:
        return ErrorResponse(message=f"Error editing metadata: {str(e)}")


@mcp.tool(
    name="media_get_artwork",
    description="Get images for a specific media item",
    tags={ToolTag.READ.value},
    annotations=ToolAnnotations(readOnlyHint=True),
)
@log_tool_call
async def media_get_artwork(
    media_title: str | None = None,
    media_id: int | None = None,
    library_name: str | None = None,
    image_types: list[str] | None = None,
    output_format: str = "base64",
    output_dir: str = "./",
) -> MediaArtworkResponse | ErrorResponse:
    """Get images for a specific media item.

    Args:
        media_title: Title of the media to get images for (optional if media_id is provided)
        media_id: ID of the media to get images for (optional if media_title is provided)
        library_name: Optional library name to limit search to when using media_title
        image_types: List of image types to get (poster, art/background, logo, banner, thumb)
        output_format: Format to return image data in (base64, url, or file_path)
        output_dir: Directory to save images to when using file output format
    """
    if image_types is None:
        image_types = ["poster"]
    try:
        plex = connect_to_plex()

        # Validate that at least one identifier is provided
        if not media_id and not media_title:
            return ErrorResponse(message="Either media_id or media_title must be provided")

        # Find the media
        media = None

        # If media_id is provided, use it to directly fetch the media
        if media_id:
            try:
                media = plex.fetchItem(media_id)
                if not media:
                    return ErrorResponse(message=f"Media with ID '{media_id}' not found")
            except Exception as e:
                return ErrorResponse(message=f"Error fetching media by ID: {str(e)}")
        else:
            # Search for the media by title
            results = []
            if library_name:
                try:
                    library = plex.library.section(library_name)
                    results = library.search(query=media_title)
                except NotFound:
                    return ErrorResponse(message=f"Library '{library_name}' not found")
            else:
                # Search in all libraries
                results = plex.search(query=media_title)

            if not results:
                return ErrorResponse(message=f"No media found matching '{media_title}'")

            # If multiple results, return the possible matches
            if len(results) > 1:
                matches = []
                for item in results:
                    matches.append(
                        {
                            "title": getattr(item, "title", "Unknown"),
                            "id": getattr(item, "ratingKey", None),
                            "type": getattr(item, "type", "unknown"),
                            "year": getattr(item, "year", None),
                        }
                    )
                return MediaArtworkResponse(items=matches)

            media = results[0]

        # Map image types to their URL attributes and collection methods
        image_map = {
            "poster": {"url_attr": "thumbUrl", "collection_method": "posters"},
            "thumbnail": {"url_attr": "thumbUrl", "collection_method": "posters"},
            "thumb": {"url_attr": "thumbUrl", "collection_method": "posters"},
            "background": {"url_attr": "artUrl", "collection_method": "arts"},
            "art": {"url_attr": "artUrl", "collection_method": "arts"},
            "logo": {"url_attr": "logoUrl", "collection_method": "logos"},
            "banner": {"url_attr": "bannerUrl", "collection_method": "None"},
        }

        # Extract requested images
        result: dict[str, Any] = {}

        for img_type in image_types:
            img_type = img_type.lower()
            if img_type not in image_map:
                result[img_type] = {"error": f"Invalid image type: {img_type}"}
                continue

            url_attr = image_map[img_type]["url_attr"]
            collection_method = image_map[img_type]["collection_method"]

            # Check if this attribute exists on the media object
            if not hasattr(media, url_attr):
                result[img_type] = {"error": f"This media item doesn't have {img_type} artwork"}
                continue

            img_url = getattr(media, url_attr)
            if not img_url:
                result[img_type] = {"error": f"No {img_type} artwork found for this media"}
                continue

            # Get available artwork versions
            available_versions = []
            if (
                collection_method != "None"
                and hasattr(media, collection_method)
                and callable(getattr(media, collection_method))
            ):
                with contextlib.suppress(builtins.BaseException):
                    available_versions = getattr(media, collection_method)()

            # Handle different output formats
            if output_format == "url":
                result[img_type] = {
                    "filename": f"{media.title}_{img_type}.jpg",
                    "type": img_type,
                    "url": img_url,
                    "versions_available": len(available_versions),
                }
                continue

            # Get the image data
            import requests

            response = requests.get(img_url)

            if response.status_code != 200:
                result[img_type] = {
                    "error": f"Failed to download {img_type} image: HTTP {response.status_code}"
                }
                continue

            image_data = response.content

            # Handle file output
            if output_format == "file_path":
                file_path = os.path.join(output_dir, f"{media.title}_{img_type}.jpg")

                # Save the file
                try:
                    with open(file_path, "wb") as f:
                        f.write(image_data)
                    result[img_type] = {
                        "filename": file_path,
                        "type": img_type,
                        "path": os.path.abspath(file_path),
                        "versions_available": len(available_versions),
                    }
                except Exception as e:
                    result[img_type] = {"error": f"Failed to save image file: {str(e)}"}

            # Handle base64 output
            elif output_format == "base64":
                import base64

                b64_data = base64.b64encode(image_data).decode("utf-8")
                result[img_type] = {
                    "filename": f"{media.title}_{img_type}.jpg",
                    "type": img_type,
                    "base64": b64_data,
                    "versions_available": len(available_versions),
                }

            else:
                result[img_type] = {"error": f"Invalid output format: {output_format}"}

        # Return all results
        return MediaArtworkResponse(items=result)

    except Exception as e:
        return ErrorResponse(message=f"Error getting images: {str(e)}")


@mcp.tool(
    name="media_delete",
    description="Delete a media item from the Plex library",
    tags={ToolTag.DELETE.value},
    annotations=ToolAnnotations(destructiveHint=True, idempotentHint=True),
)
@log_tool_call
async def media_delete(
    media_title: str | None = None,
    media_id: int | None = None,
    library_name: str | None = None,
) -> MediaDeleteResponse | MediaDetailsListResponse | ErrorResponse:
    """Delete a media item from the Plex library.

    Args:
        media_title: Title of the media to delete (optional if media_id is provided)
        media_id: ID of the media to delete (optional if media_title is provided)
        library_name: Optional library name to limit search to when using media_title
    """
    try:
        plex = connect_to_plex()

        # Validate that at least one identifier is provided
        if not media_id and not media_title:
            return ErrorResponse(message="Either media_id or media_title must be provided")

        # Find the media
        media = None

        # If media_id is provided, use it to directly fetch the media
        if media_id:
            try:
                # Try fetching by ratingKey
                try:
                    media = plex.fetchItem(media_id)
                except Exception:
                    # If that fails, try searching in all libraries
                    media = None

                if not media:
                    return ErrorResponse(message=f"Media with ID '{media_id}' not found")

                # Get the file path for information
                file_paths = []
                try:
                    if hasattr(media, "media") and media.media:
                        for media_item in media.media:
                            if hasattr(media_item, "parts") and media_item.parts:
                                for part in media_item.parts:
                                    if hasattr(part, "file") and part.file:
                                        file_paths.append(part.file)
                except Exception:
                    pass

                # Store the title to return after deletion
                media_title_to_return = media.title
                media_type = getattr(media, "type", "unknown")

                # Perform the deletion
                try:
                    media.delete()
                    return MediaDeleteResponse(
                        deleted=True,
                        title=media_title_to_return,
                        type=media_type,
                        files_on_disk=file_paths,
                    )
                except Exception as delete_error:
                    return ErrorResponse(message=f"Error during deletion: {str(delete_error)}")

            except Exception as e:
                return ErrorResponse(message=f"Error fetching media by ID: {str(e)}")
        else:
            # Search for the media by title
            results = []
            if library_name:
                try:
                    library = plex.library.section(library_name)
                    results = library.search(query=media_title)
                except NotFound:
                    return ErrorResponse(message=f"Library '{library_name}' not found")
            else:
                # Search in all libraries
                results = plex.search(query=media_title)

            if not results:
                return ErrorResponse(message=f"No media found matching '{media_title}'")

            # Filter results to only include valid media types
            valid_media_results = []
            for item in results:
                if hasattr(item, "type") and getattr(item, "type", None) in [
                    "movie",
                    "show",
                    "episode",
                    "season",
                    "artist",
                    "album",
                    "track",
                ]:
                    valid_media_results.append(item)

            # If no valid media results, return an error
            if not valid_media_results:
                return ErrorResponse(
                    message=f"Found results for '{media_title}' but none were valid media items"
                )

            # When searching by title, always return multiple matches if multiple are found
            # This allows the user to select the specific media item they want to delete
            if len(valid_media_results) > 1:
                matches = []
                for item in valid_media_results:
                    try:
                        match_data = {
                            "title": getattr(item, "title", "Unknown"),
                            "id": getattr(item, "ratingKey", None),
                            "type": getattr(item, "type", "unknown"),
                        }

                        # Add year if available (helps differentiate movies with same title)
                        if hasattr(item, "year"):
                            match_data["year"] = item.year

                        # Add library info if available
                        if hasattr(item, "librarySectionTitle"):
                            match_data["library"] = item.librarySectionTitle

                        # Add additional disambiguation info based on type
                        if item.type == "episode":
                            if hasattr(item, "grandparentTitle"):
                                match_data["show"] = item.grandparentTitle
                            if hasattr(item, "parentIndex"):
                                match_data["season"] = item.parentIndex
                            if hasattr(item, "index"):
                                match_data["episode"] = item.index
                        elif item.type == "season":
                            if hasattr(item, "parentTitle"):
                                match_data["show"] = item.parentTitle
                            if hasattr(item, "index"):
                                match_data["season_number"] = item.index
                        elif item.type == "album":
                            if hasattr(item, "parentTitle"):
                                match_data["artist"] = item.parentTitle
                        elif item.type == "track":
                            if hasattr(item, "grandparentTitle"):
                                match_data["artist"] = item.grandparentTitle
                            if hasattr(item, "parentTitle"):
                                match_data["album"] = item.parentTitle

                        matches.append(match_data)
                    except Exception:
                        # Skip items that cause errors
                        continue

                if matches:
                    return MediaDetailsListResponse(items=matches)
                else:
                    return ErrorResponse(
                        message=f"Found results for '{media_title}' but none had valid attributes"
                    )
            else:
                # Use the single valid result
                media = valid_media_results[0]

                # Get the file path for information
                file_paths = []
                try:
                    if hasattr(media, "media") and media.media:
                        for media_item in media.media:
                            if hasattr(media_item, "parts") and media_item.parts:
                                for part in media_item.parts:
                                    if hasattr(part, "file") and part.file:
                                        file_paths.append(part.file)
                except Exception:
                    pass

                # Store the title to return after deletion
                media_title_to_return = media.title
                media_type = getattr(media, "type", "unknown")

                # Perform the deletion
                try:
                    media.delete()
                    return MediaDeleteResponse(
                        deleted=True,
                        title=media_title_to_return,
                        type=media_type,
                        files_on_disk=file_paths,
                    )
                except Exception as delete_error:
                    return ErrorResponse(message=f"Error during deletion: {str(delete_error)}")

    except Exception as e:
        return ErrorResponse(message=f"Error deleting media: {str(e)}")


@mcp.tool(
    name="media_set_artwork",
    description="Set artwork for a specific media item",
    tags={ToolTag.WRITE.value},
    annotations=ToolAnnotations(idempotentHint=True),
)
@log_tool_call
async def media_set_artwork(
    media_title: str,
    library_name: str | None = None,
    art_type: str = "poster",
    filepath: str | None = None,
    url: str | None = None,
    lock: bool = False,
) -> MediaSetArtworkResponse | ErrorResponse:
    """Set artwork for a specific media item.

    Args:
        media_title: Title of the media to set artwork for
        library_name: Optional library name to limit search to
        art_type: Type of artwork to set (poster, background/art, logo)
        filepath: Path to the local image file
        url: URL to the image file
        lock: Whether to lock the artwork to prevent Plex from changing it
    """
    try:
        if not filepath and not url:
            return ErrorResponse(message="Either filepath or url must be provided.")

        if filepath and url:
            return ErrorResponse(message="Please provide either filepath OR url, not both.")

        # Normalize art type
        art_type = art_type.lower()
        valid_types = ["poster", "background", "art", "logo"]

        if art_type not in valid_types:
            return ErrorResponse(
                message=f"Invalid art type: {art_type}. Supported types: {', '.join(valid_types)}"
            )

        # Map art types to their upload methods
        upload_map = {
            "poster": "uploadPoster",
            "background": "uploadArt",
            "art": "uploadArt",
            "logo": "uploadLogo",
        }

        # Map art types to their lock methods
        lock_map = {
            "poster": "lockPoster",
            "background": "lockArt",
            "art": "lockArt",
            "logo": "lockLogo",
        }

        plex = connect_to_plex()

        # Search for the media
        if library_name:
            try:
                library = plex.library.section(library_name)
                results = library.search(query=media_title)
            except NotFound:
                return ErrorResponse(message=f"Library '{library_name}' not found.")
        else:
            results = plex.search(query=media_title)

        if not results:
            return ErrorResponse(message=f"No media found matching '{media_title}'.")

        if len(results) > 1:
            return ErrorResponse(
                message=f"Multiple items found with title '{media_title}'. Please specify a library or use a more specific title."
            )

        media = results[0]

        # Check if the object supports this art type
        upload_method = upload_map.get(art_type)
        if not upload_method or not hasattr(media, upload_method):
            return ErrorResponse(
                message=f"This media item doesn't support setting {art_type} artwork."
            )

        # Upload the artwork
        upload_fn = getattr(media, upload_method)

        if filepath:
            if not os.path.isfile(filepath):
                return ErrorResponse(message=f"Artwork file not found: {filepath}")
            upload_fn(filepath=filepath)
        else:  # url
            upload_fn(url=url)

        # Lock the artwork if requested
        if lock:
            lock_method = lock_map.get(art_type)
            if lock_method and hasattr(media, lock_method):
                lock_fn = getattr(media, lock_method)
                lock_fn()
                return MediaSetArtworkResponse(
                    message=f"Successfully set and locked {art_type} artwork for '{media.title}'."
                )
            else:
                return ErrorResponse(
                    message=f"No lock method found for {art_type} for artwork '{media.title}'."
                )

        return MediaSetArtworkResponse(
            message=f"Successfully set {art_type} artwork for '{media.title}'."
        )
    except Exception as e:
        return ErrorResponse(message=f"Error setting {art_type} artwork: {str(e)}")


@mcp.tool(
    name="media_list_available_artwork",
    description="List all available artwork for a specific media item",
    tags={ToolTag.READ.value},
    annotations=ToolAnnotations(readOnlyHint=True),
)
@log_tool_call
async def media_list_available_artwork(
    media_title: str | None = None,
    media_id: int | None = None,
    library_name: str | None = None,
    art_type: str = "poster",
) -> MediaListArtworkResponse | MediaDetailsListResponse | ErrorResponse:
    """List all available artwork for a specific media item.

    Args:
        media_title: Title of the media to list artwork for (optional if media_id is provided)
        media_id: ID of the media to list artwork for (optional if media_title is provided)
        library_name: Optional library name to limit search to when using media_title
        art_type: Type of artwork to list (poster, background/art, logo)
    """
    try:
        # Validate that at least one identifier is provided
        if not media_id and not media_title:
            return ErrorResponse(message="Either media_id or media_title must be provided")

        # Normalize art type
        art_type = art_type.lower()

        # Map art types to their methods that return available artwork
        art_methods = {"poster": "posters", "background": "arts", "art": "arts", "logo": "logos"}

        if art_type not in art_methods:
            return ErrorResponse(
                message=f"Invalid art type: {art_type}. Supported types: {', '.join(art_methods.keys())}"
            )

        plex = connect_to_plex()

        # Find the media
        media = None

        # If media_id is provided, use it to directly fetch the media
        if media_id:
            try:
                media = plex.fetchItem(media_id)
                if not media:
                    return ErrorResponse(message=f"Media with ID '{media_id}' not found")

                # Verify object type is a media item that can have artwork
                if not hasattr(media, "type") or getattr(media, "type", None) not in [
                    "movie",
                    "show",
                    "episode",
                    "season",
                    "artist",
                    "album",
                    "track",
                ]:
                    return ErrorResponse(
                        message=f"The item with ID {media_id} is not a media item that can have artwork"
                    )
            except Exception as e:
                return ErrorResponse(message=f"Error fetching media by ID: {str(e)}")
        else:
            # Search for the media by title
            if library_name:
                try:
                    library = plex.library.section(library_name)
                    results = library.search(query=media_title)
                except NotFound:
                    return ErrorResponse(message=f"Library '{library_name}' not found")
            else:
                results = plex.search(query=media_title)

            if not results:
                return ErrorResponse(message=f"No media found matching '{media_title}'")

            # Filter results to only include valid media types
            valid_media_results = []
            for item in results:
                if hasattr(item, "type") and getattr(item, "type", None) in [
                    "movie",
                    "show",
                    "episode",
                    "season",
                    "artist",
                    "album",
                    "track",
                ]:
                    valid_media_results.append(item)

            # If no valid media results, return an error
            if not valid_media_results:
                return ErrorResponse(
                    message=f"Found results for '{media_title}' but none were valid media items that can have artwork"
                )

            # When searching by title, always return multiple matches if multiple are found
            # This allows the user to select the specific media item they want
            if len(valid_media_results) > 1:
                matches = []
                for item in valid_media_results:
                    try:
                        match_data = {
                            "title": getattr(item, "title", "Unknown"),
                            "id": getattr(item, "ratingKey", None),
                            "type": getattr(item, "type", "unknown"),
                        }

                        # Add year if available (helps differentiate movies with same title)
                        if hasattr(item, "year"):
                            match_data["year"] = item.year

                        # Add additional disambiguation info based on type
                        if item.type == "episode":
                            if hasattr(item, "grandparentTitle"):
                                match_data["show"] = item.grandparentTitle
                            if hasattr(item, "parentIndex"):
                                match_data["season"] = item.parentIndex
                            if hasattr(item, "index"):
                                match_data["episode"] = item.index
                        elif item.type == "season":
                            if hasattr(item, "parentTitle"):
                                match_data["show"] = item.parentTitle
                            if hasattr(item, "index"):
                                match_data["season_number"] = item.index

                        matches.append(match_data)
                    except Exception:
                        # Skip items that cause errors
                        continue

                if matches:
                    return MediaDetailsListResponse(items=matches)
                else:
                    return ErrorResponse(
                        message=f"Found results for '{media_title}' but none had valid attributes"
                    )
            else:
                # Use the single valid result
                media = valid_media_results[0]

        # Check if the object supports this art type
        art_method = art_methods.get(art_type, "")
        if not hasattr(media, art_method):
            return ErrorResponse(message=f"This media item doesn't support {art_type} artwork")

        # Get available artwork safely
        try:
            get_art_fn = getattr(media, art_method)
            artwork_list = get_art_fn()

            if not artwork_list:
                return ErrorResponse(message=f"No {art_type} artwork found for media")

            # Build response as JSON
            artwork_info: list[dict[str, str | int | bool | None] | AvailableArtworkItem] = []

            for i, art in enumerate(artwork_list, 1):
                art_data = {
                    "index": i,
                    "provider": getattr(art, "provider", "Unknown"),
                    "url": getattr(art, "key", None),
                    "selected": getattr(art, "selected", False),
                    "rating_key": getattr(art, "ratingKey", None)
                    if hasattr(art, "ratingKey")
                    else None,
                }
                artwork_info.append(art_data)

            return MediaListArtworkResponse(
                media_title=getattr(media, "title", "Unknown"),
                media_id=getattr(media, "ratingKey", None),
                art_type=art_type,
                count=len(artwork_info),
                artwork=artwork_info,
            )
        except Exception as art_error:
            return ErrorResponse(message=f"Error retrieving {art_type} artwork: {str(art_error)}")
    except Exception as e:
        return ErrorResponse(message=f"Error listing {art_type} artwork: {str(e)}")
