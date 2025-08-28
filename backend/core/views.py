from django.http import JsonResponse
from django.db.models import Q, Count
from django.shortcuts import get_object_or_404
from rest_framework import viewsets, status, permissions
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework_simplejwt.tokens import RefreshToken
from .models import User, Post, Comment, Like, Follow, Message, Notification
from .serializers import (
    UserSerializer, PostSerializer, CommentSerializer, MessageSerializer,
    NotificationSerializer, RegisterSerializer, LoginSerializer
)

def health(request):
    return JsonResponse({"status": "ok"})

class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            refresh = RefreshToken.for_user(user)
            return Response({
                'user': UserSerializer(user).data,
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            }, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.validated_data['user']
            refresh = RefreshToken.for_user(user)
            return Response({
                'user': UserSerializer(user).data,
                'refresh': str(refresh),
                'access': str(refresh.access_token),
            })
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class ProfileView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        serializer = UserSerializer(request.user, context={'request': request})
        return Response(serializer.data)

    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True, context={'request': request})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

class UserViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_serializer_context(self):
        return {'request': self.request}

    @action(detail=True, methods=['get'])
    def posts(self, request, pk=None):
        user = self.get_object()
        posts = Post.objects.filter(user=user)
        if user != request.user and user.is_private:
            if not Follow.objects.filter(follower=request.user, following=user).exists():
                posts = posts.none()
        
        page = self.paginate_queryset(posts)
        if page is not None:
            serializer = PostSerializer(page, many=True, context={'request': request})
            return self.get_paginated_response(serializer.data)
        
        serializer = PostSerializer(posts, many=True, context={'request': request})
        return Response(serializer.data)

class PostViewSet(viewsets.ModelViewSet):
    serializer_class = PostSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Post.objects.filter(user=self.request.user)

    def get_serializer_context(self):
        return {'request': self.request}

    def perform_create(self, serializer):
        post = serializer.save(user=self.request.user)
        # Update user posts count
        self.request.user.posts_count = Post.objects.filter(user=self.request.user).count()
        self.request.user.save()

    @action(detail=True, methods=['get'])
    def comments(self, request, pk=None):
        post = self.get_object()
        comments = Comment.objects.filter(post=post)
        page = self.paginate_queryset(comments)
        if page is not None:
            serializer = CommentSerializer(page, many=True, context={'request': request})
            return self.get_paginated_response(serializer.data)
        
        serializer = CommentSerializer(comments, many=True, context={'request': request})
        return Response(serializer.data)

class CommentViewSet(viewsets.ModelViewSet):
    serializer_class = CommentSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Comment.objects.all()

    def get_serializer_context(self):
        return {'request': self.request}

    def perform_create(self, serializer):
        comment = serializer.save(user=self.request.user)
        # Update post comments count
        post = comment.post
        post.comments_count = Comment.objects.filter(post=post).count()
        post.save()
        
        # Create notification
        if comment.user != post.user:
            Notification.objects.create(
                recipient=post.user,
                sender=comment.user,
                notification_type='comment',
                post=post
            )

class LikePostView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, post_id):
        post = get_object_or_404(Post, id=post_id)
        like, created = Like.objects.get_or_create(user=request.user, post=post)
        
        if created:
            # Update post likes count
            post.likes_count = Like.objects.filter(post=post).count()
            post.save()
            
            # Create notification
            if request.user != post.user:
                Notification.objects.create(
                    recipient=post.user,
                    sender=request.user,
                    notification_type='like',
                    post=post
                )
            return Response({'liked': True}, status=status.HTTP_201_CREATED)
        else:
            like.delete()
            # Update post likes count
            post.likes_count = Like.objects.filter(post=post).count()
            post.save()
            return Response({'liked': False}, status=status.HTTP_200_OK)

class FollowUserView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, user_id):
        user_to_follow = get_object_or_404(User, id=user_id)
        
        if request.user == user_to_follow:
            return Response({'error': 'Cannot follow yourself'}, status=status.HTTP_400_BAD_REQUEST)
        
        follow, created = Follow.objects.get_or_create(
            follower=request.user,
            following=user_to_follow
        )
        
        if created:
            # Update counts
            request.user.following_count = Follow.objects.filter(follower=request.user).count()
            request.user.save()
            user_to_follow.followers_count = Follow.objects.filter(following=user_to_follow).count()
            user_to_follow.save()
            
            # Create notification
            Notification.objects.create(
                recipient=user_to_follow,
                sender=request.user,
                notification_type='follow'
            )
            return Response({'following': True}, status=status.HTTP_201_CREATED)
        else:
            follow.delete()
            # Update counts
            request.user.following_count = Follow.objects.filter(follower=request.user).count()
            request.user.save()
            user_to_follow.followers_count = Follow.objects.filter(following=user_to_follow).count()
            user_to_follow.save()
            return Response({'following': False}, status=status.HTTP_200_OK)

class FeedView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Get posts from users the current user follows
        following_users = Follow.objects.filter(follower=request.user).values_list('following', flat=True)
        posts = Post.objects.filter(
            Q(user__in=following_users) | Q(user=request.user)
        ).select_related('user').prefetch_related('likes', 'comments')
        
        # Pagination would be handled by DRF pagination
        serializer = PostSerializer(posts[:20], many=True, context={'request': request})
        return Response(serializer.data)

class ExploreView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        # Get public posts with most likes
        posts = Post.objects.filter(is_private=False).annotate(
            likes_count=Count('likes')
        ).order_by('-likes_count', '-created_at')[:50]
        
        serializer = PostSerializer(posts, many=True, context={'request': request})
        return Response(serializer.data)

class SearchView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        query = request.query_params.get('q', '')
        if not query:
            return Response({'users': [], 'posts': []})
        
        # Search users
        users = User.objects.filter(
            Q(username__icontains=query) | Q(email__icontains=query)
        )[:10]
        
        # Search posts by caption
        posts = Post.objects.filter(
            caption__icontains=query,
            is_private=False
        )[:10]
        
        return Response({
            'users': UserSerializer(users, many=True, context={'request': request}).data,
            'posts': PostSerializer(posts, many=True, context={'request': request}).data
        })

class MessageViewSet(viewsets.ModelViewSet):
    serializer_class = MessageSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Message.objects.filter(
            Q(sender=self.request.user) | Q(recipient=self.request.user)
        )

    def get_serializer_context(self):
        return {'request': self.request}

    def perform_create(self, serializer):
        message = serializer.save(sender=self.request.user)
        
        # Create notification
        Notification.objects.create(
            recipient=message.recipient,
            sender=message.sender,
            notification_type='message'
        )

    @action(detail=False, methods=['get'])
    def conversations(self, request):
        # Get unique conversations
        user = request.user
        conversations = Message.objects.filter(
            Q(sender=user) | Q(recipient=user)
        ).values('sender', 'recipient').annotate(
            last_message_time=Count('created_at')
        ).order_by('-last_message_time')
        
        # This is a simplified version - in production you'd want more sophisticated logic
        return Response(conversations)

class NotificationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Notification.objects.filter(recipient=self.request.user)

    def get_serializer_context(self):
        return {'request': self.request}

    @action(detail=True, methods=['post'])
    def mark_read(self, request, pk=None):
        notification = self.get_object()
        notification.is_read = True
        notification.save()
        return Response({'status': 'marked as read'})

    @action(detail=False, methods=['post'])
    def mark_all_read(self, request):
        Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
        return Response({'status': 'all marked as read'})

class UnreadMessageCountView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        count = Message.objects.filter(
            recipient=request.user,
            is_read=False
        ).count()
        return Response({'count': count})
