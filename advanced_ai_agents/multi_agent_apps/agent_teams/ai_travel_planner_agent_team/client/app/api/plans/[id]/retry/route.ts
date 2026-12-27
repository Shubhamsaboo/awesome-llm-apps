import { auth } from '@/lib/auth';
import { NextRequest, NextResponse } from 'next/server';
import { prisma } from '@/lib/prisma';

export async function POST(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> }
) {
  let pending: string | undefined;
  try {
    const session = await auth.api.getSession({ headers: request.headers });
    const userId = session?.user.id;
    if (!userId) return NextResponse.json({ error: 'Sign in required' }, { status: 401 });
    const secret = process.env.BACKEND_API_SECRET?.trim();
    if (!secret || !process.env.BACKEND_API_URL) {
      return NextResponse.json({ error: 'Plan service unavailable' }, { status: 503 });
    }
    const { id } = await params;

    // First check if the plan exists
    const tripPlan = await prisma.tripPlan.findUnique({
      where: { id, userId },
      include: {
        status: true,
        output: true,
      },
    });

    if (!tripPlan) {
      return NextResponse.json(
        {
          success: false,
          message: 'Trip plan not found'
        },
        { status: 404 }
      );
    }

    // Update the status to pending/processing
    await prisma.tripPlanStatus.upsert({
      where: { tripPlanId: id },
      update: {
        status: 'processing',
        currentStep: 'Restarting trip plan generation...',
      },
      create: {
        tripPlanId: id,
        status: 'processing',
        currentStep: 'Restarting trip plan generation...',
      },
    });

    // Prepare the request body for the backend API
    pending = id;
    const requestBody = {
      trip_plan_id: id,
      travel_plan: {
        name: tripPlan.name,
        destination: tripPlan.destination,
        starting_location: tripPlan.startingLocation,
        travel_dates: {
          start: tripPlan.travelDatesStart,
          end: tripPlan.travelDatesEnd || ""
        },
        date_input_type: tripPlan.dateInputType,
        duration: tripPlan.duration,
        traveling_with: tripPlan.travelingWith,
        adults: tripPlan.adults,
        children: tripPlan.children,
        age_groups: tripPlan.ageGroups,
        budget: tripPlan.budget,
        budget_currency: tripPlan.budgetCurrency,
        travel_style: tripPlan.travelStyle,
        budget_flexible: tripPlan.budgetFlexible,
        vibes: tripPlan.vibes,
        priorities: tripPlan.priorities,
        interests: tripPlan.interests || "",
        rooms: tripPlan.rooms,
        pace: tripPlan.pace,
        been_there_before: tripPlan.beenThereBefore || "",
        loved_places: tripPlan.lovedPlaces || "",
        additional_info: tripPlan.additionalInfo || ""
      }
    };

    // Call backend API to trigger trip planning again
    const backendResponse = await fetch(`${process.env.BACKEND_API_URL}/api/plan/trigger`, {
      method: 'POST',
      redirect: 'error',
      signal: AbortSignal.timeout(30000),
      headers: {
        'Content-Type': 'application/json',
        'X-Plan-Key': secret,
      },
      body: JSON.stringify(requestBody)
    });

    if (!backendResponse.ok) throw new Error('Plan service rejected the request');
    const responseData = await backendResponse.json();

    return NextResponse.json(
      {
        success: true,
        message: 'Trip planning retry triggered successfully',
        response: responseData
      },
      { status: 200 }
    );
  } catch {
    if (pending) {
      const failure = { status: 'failed', currentStep: 'Could not start planning' };
      await prisma.tripPlanStatus.upsert({
        where: { tripPlanId: pending },
        create: { tripPlanId: pending, ...failure },
        update: failure,
      }).catch(() => console.error('Could not record failed plan submission'));
    }

    return NextResponse.json(
      {
        success: false,
        message: 'Failed to retry trip plan'
      },
      { status: 500 }
    );
  }
}