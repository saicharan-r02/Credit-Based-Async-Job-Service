from rest_framework import serializers

class BaseSerializer(serializers.ModelSerializer):
    def __init__(self,*args,**kwargs):
        self.disable_filtering=kwargs.pop("disable_filtering",False)
        super().__init__(*args,**kwargs)